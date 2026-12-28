import asyncio

import sqlalchemy
from app import database
from app.luna.tasks import create_task, execute_task, get_task
from sqlalchemy.orm import sessionmaker


def _db():
    engine = sqlalchemy.create_engine('sqlite+pysqlite:///:memory:', future=True, connect_args={'check_same_thread': False})
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    database.engine = engine
    database.SessionLocal = Session
    database._schema_ready = False
    database.Base.metadata.create_all(bind=engine)
    return engine, Session()


def test_task_executes_read_only_tool():
    engine, db = _db()
    try:
        task = create_task(db, 'u1', 'Check wardrobe', [{'tool': 'get_wardrobe', 'args': {}}])
        out = asyncio.run(execute_task(db, 'u1', task['task_id']))
        assert out['status'] in {'completed', 'failed'}
        assert out['steps'][0]['tool'] == 'get_wardrobe'
        assert out['steps'][0]['status'] in {'completed', 'failed'}
    finally:
        db.close(); engine.dispose()


def test_task_rejects_unknown_tool():
    engine, db = _db()
    try:
        try:
            create_task(db, 'u1', 'bad', [{'tool': 'rm_rf', 'args': {}}])
            assert False, 'expected ValueError'
        except ValueError:
            pass
    finally:
        db.close(); engine.dispose()
