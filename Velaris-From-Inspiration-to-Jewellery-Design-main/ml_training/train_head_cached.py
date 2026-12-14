"""
ml_training/train_head_cached.py — CPU-feasible head-only training.

The original train_type_classifier.py / train_style_classifier.py fine-tune
end-to-end (phase 2 unfreezes the whole EfficientNet), which is a GPU-class
job. This script keeps their exact checkpoint contract (full EfficientNet-B0
state_dict + class_to_idx.json under backend/ml/checkpoints/) but trains
only the classifier head:

  1. Frozen ImageNet EfficientNet-B0 features are extracted once per image
     (plus a horizontal-flip copy for the train split).
  2. A class-weighted linear head is trained on the cached features
     (seconds on CPU). Feature standardisation is folded into the final
     Linear weights, so the saved model consumes raw backbone features
     exactly like the runtime loaders expect.
  3. Val/test accuracy + confusion are printed and written to
     ml_training/results/<name>_evaluation.json.

Honest scope: head-only transfer learning on frozen features — no backbone
fine-tuning. Accuracy will typically trail a full fine-tune; the numbers
below say exactly how far it gets on this machine.

Usage:
    python ml_training/train_head_cached.py --data ml_training/data --name type_classifier
    python ml_training/train_head_cached.py --data ml_training/data_style --name style_classifier
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch import nn
from torchvision import datasets, models, transforms

IMG_SIZE = 224
BATCH = 32
DEVICE = torch.device("cpu")

EVAL_TRANSFORM = transforms.Compose([
    transforms.Resize((IMG_SIZE, IMG_SIZE)),
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
])


def build_backbone(num_classes: int) -> nn.Module:
    model = models.efficientnet_b0(weights=models.EfficientNet_B0_Weights.IMAGENET1K_V1)
    model.classifier[1] = nn.Linear(model.classifier[1].in_features, num_classes)
    model.eval()
    for param in model.parameters():
        param.requires_grad = False
    return model


@torch.no_grad()
def extract(model: nn.Module, loader) -> tuple[np.ndarray, np.ndarray]:
    feats: list[torch.Tensor] = []
    labels: list[torch.Tensor] = []
    for images, targets in loader:
        pooled = model.avgpool(model.features(images)).flatten(1)
        feats.append(pooled.cpu())
        labels.append(targets.cpu())
    return torch.cat(feats).numpy(), torch.cat(labels).numpy()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--name", required=True, help="checkpoint base name, e.g. type_classifier")
    parser.add_argument("--epochs", type=int, default=400)
    args = parser.parse_args()

    data_dir = Path(args.data)
    ckpt_dir = Path(__file__).parent.parent / "backend" / "ml" / "checkpoints"
    results_dir = Path(__file__).parent / "results"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)

    train_ds = datasets.ImageFolder(data_dir / "train", transform=EVAL_TRANSFORM)
    val_ds = datasets.ImageFolder(data_dir / "val", transform=EVAL_TRANSFORM)
    test_ds = datasets.ImageFolder(data_dir / "test", transform=EVAL_TRANSFORM)
    class_to_idx = train_ds.class_to_idx
    idx_to_class = {v: k for k, v in class_to_idx.items()}
    num_classes = len(class_to_idx)
    print(f"[{args.name}] classes={class_to_idx} train={len(train_ds)} val={len(val_ds)} test={len(test_ds)}")

    model = build_backbone(num_classes)

    def loader(ds, shuffle=False):
        return torch.utils.data.DataLoader(ds, batch_size=BATCH, shuffle=shuffle, num_workers=2)

    t0 = time.time()
    x_train, y_train = extract(model, loader(train_ds))
    # One flipped copy of every training image doubles the head's data cheaply.
    flipped_ds = datasets.ImageFolder(data_dir / "train", transform=transforms.Compose([
        transforms.Resize((IMG_SIZE, IMG_SIZE)),
        transforms.RandomHorizontalFlip(p=1.0),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ]))
    x_flip, y_flip = extract(model, loader(flipped_ds))
    x_train = np.vstack([x_train, x_flip])
    y_train = np.concatenate([y_train, y_flip])
    x_val, y_val = extract(model, loader(val_ds))
    x_test, y_test = extract(model, loader(test_ds))
    print(f"[{args.name}] feature extraction {time.time()-t0:.1f}s  train_feats={x_train.shape}")

    mean = x_train.mean(axis=0)
    std = x_train.std(axis=0) + 1e-6

    def standardise(x):
        return (x - mean) / std

    counts = np.bincount(y_train, minlength=num_classes).astype(np.float64)
    weights = torch.tensor(counts.sum() / (num_classes * np.maximum(counts, 1)), dtype=torch.float32)
    head = nn.Linear(x_train.shape[1], num_classes)
    opt = torch.optim.Adam(head.parameters(), lr=0.01, weight_decay=1e-3)
    criterion = nn.CrossEntropyLoss(weight=weights)
    xt = torch.tensor(standardise(x_train), dtype=torch.float32)
    yt = torch.tensor(y_train, dtype=torch.long)
    best_val = 0.0
    best_state = None
    for _epoch in range(args.epochs):
        head.train()
        opt.zero_grad()
        loss = criterion(head(xt), yt)
        loss.backward()
        opt.step()
        head.eval()
        with torch.no_grad():
            val_pred = head(torch.tensor(standardise(x_val), dtype=torch.float32)).argmax(1).numpy()
        val_acc = float((val_pred == y_val).mean())
        if val_acc > best_val:
            best_val = val_acc
            best_state = {k: v.cpu().clone() for k, v in head.state_dict().items()}
    head.load_state_dict(best_state)
    head.eval()

    def evaluate(x, y):
        with torch.no_grad():
            pred = head(torch.tensor(standardise(x), dtype=torch.float32)).argmax(1).numpy()
        acc = float((pred == y).mean())
        confusion = np.zeros((num_classes, num_classes), dtype=int)
        for true_i, pred_i in zip(y, pred):
            confusion[true_i, pred_i] += 1
        return acc, confusion

    val_acc, val_conf = evaluate(x_val, y_val)
    test_acc, test_conf = evaluate(x_test, y_test)
    print(f"[{args.name}] val_acc={val_acc:.3f} test_acc={test_acc:.3f}")
    labels = [idx_to_class[i] for i in range(num_classes)]
    print(f"[{args.name}] test confusion (rows=true {labels}):\n{test_conf}")

    # Fold standardisation into the Linear so the checkpointed EfficientNet
    # (raw features -> classifier) reproduces this head exactly.
    w = head.weight.detach().numpy() / std[None, :]
    b = head.bias.detach().numpy() - (head.weight.detach().numpy() * (mean / std)[None, :]).sum(axis=1)
    model.classifier[1] = nn.Linear(w.shape[1], num_classes)
    with torch.no_grad():
        model.classifier[1].weight.copy_(torch.tensor(w, dtype=torch.float32))
        model.classifier[1].bias.copy_(torch.tensor(b, dtype=torch.float32))

    ckpt_path = ckpt_dir / f"{args.name}.pt"
    torch.save(model.state_dict(), ckpt_path)
    classes_name = "class_to_idx.json" if args.name == "type_classifier" else "style_class_to_idx.json"
    with open(ckpt_dir / classes_name, "w") as f:
        json.dump(class_to_idx, f, indent=2)

    report = {
        "classifier": args.name,
        "method": "head-only transfer learning (frozen EfficientNet-B0 features, class-weighted linear head)",
        "classes": class_to_idx,
        "counts": {"train": int(len(train_ds)), "val": int(len(val_ds)), "test": int(len(test_ds))},
        "val_accuracy": val_acc,
        "test_accuracy": test_acc,
        "test_confusion_rows_true": labels,
        "test_confusion": test_conf.tolist(),
        "checkpoint": str(ckpt_path),
        "extraction_seconds": round(time.time() - t0, 1),
    }
    with open(results_dir / f"{args.name}_evaluation.json", "w") as f:
        json.dump(report, f, indent=2)
    print(f"[{args.name}] saved {ckpt_path} + {classes_name}; report in results/{args.name}_evaluation.json")


if __name__ == "__main__":
    main()
