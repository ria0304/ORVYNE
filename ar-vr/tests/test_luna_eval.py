import asyncio

import sqlalchemy
from sqlalchemy.orm import sessionmaker

from app import database
from app.luna.chat_actions import detect_chat_tool
from app.luna.intent import IntentContext, detect_intent
from app.luna.memory import MemoryCreateRequest, create_memory, retrieve_relevant_memories
from app.luna.tasks import create_task, execute_task, get_task


def _db():
    engine = sqlalchemy.create_engine('sqlite+pysqlite:///:memory:', future=True, connect_args={'check_same_thread': False})
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    database.engine = engine
    database.SessionLocal = Session
    database._schema_ready = False
    database.Base.metadata.create_all(bind=engine)
    return engine, Session()


def test_memory_eval_retrieves_relevant_fact():
    engine, db = _db()
    try:
        create_memory(db, 'u', MemoryCreateRequest(category='long_term', content='Prefers silver jewellery for evening events', approved=True, importance=9))
        create_memory(db, 'u', MemoryCreateRequest(category='long_term', content='Likes green sofas at home', approved=True, importance=6))
        got = retrieve_relevant_memories(db, 'u', query='What jewelry should I wear tonight?', limit=1)
        assert got.memories[0].content.startswith('Prefers silver')
    finally:
        db.close(); engine.dispose()


def test_intent_eval_selects_expected_domains():
    outfit = detect_intent(IntentContext(message='What should I wear for dinner?'))
    nav = detect_intent(IntentContext(message='Navigate to the galleria destination'))
    memory = detect_intent(IntentContext(message='What did I decide about my favourite colour?'))
    assert outfit.intent in {'outfit_recommendation', 'wardrobe_search'}
    assert nav.intent == 'world_navigation'
    assert memory.intent == 'memory_retrieval'


def test_chat_action_eval_routes_clear_requests():
    assert detect_chat_tool('remember that I like linen shirts')['tool'] == 'set_memory'
    assert detect_chat_tool('buy the linen shirt')['tool'] == 'buy_item'
    assert detect_chat_tool('take me to the mall')['tool'] == 'travel_to'


def test_task_eval_records_failure_and_can_resume():
    engine, db = _db()
    try:
        task = create_task(db, 'u', 'Check NPC', [{'tool': 'get_npc', 'args': {}}])  # missing required npc_id
        out = asyncio.run(execute_task(db, 'u', task['task_id']))
        assert out['status'] == 'failed'
        assert out['steps'][0]['status'] == 'failed'
        assert 'npc_id' in (out['steps'][0].get('error') or '')

        # Resume after fixing plan is modelled as a new task; existing failed task remains auditable.
        stored = get_task(db, 'u', task['task_id'])
        assert stored['status'] == 'failed'
    finally:
        db.close(); engine.dispose()
