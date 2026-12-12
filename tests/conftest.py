import pytest

from hass_tui.config import Config
from tests.mock_ha import MockHA


@pytest.fixture
async def mock_ha():
    async with MockHA() as server:
        yield server


def make_config(mock_ha: MockHA, **overrides) -> Config:
    params = dict(url=mock_ha.url, token="test-token", reconnect_delay=0.1, event_log_size=50)
    params.update(overrides)
    return Config(**params)
