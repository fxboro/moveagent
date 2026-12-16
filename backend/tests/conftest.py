import os
import tempfile
from pathlib import Path
import pytest

_temporary = tempfile.TemporaryDirectory()
os.environ['DATABASE_URL'] = 'sqlite:///' + str(Path(_temporary.name) / 'test.db')
os.environ['AGENT_MODE'] = 'demo'

@pytest.fixture(scope='session', autouse=True)
def dispose_test_database():
    yield
    from backend.database import engine
    engine.dispose()
    _temporary.cleanup()
