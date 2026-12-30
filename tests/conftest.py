import os


def pytest_sessionstart(session):
    """
    Sets up the environment variables before any tests or app code are imported.
    """
    os.environ["BOT_TOKEN"] = "mock_token"
    # Set TEST_DB_URL to an empty, migrated database to run the tests that need one.
    os.environ["DB_URL"] = os.environ.get(
        "TEST_DB_URL", "postgresql+asyncpg://user:pass@localhost:5432/db"
    )
    os.environ["REDIS_HOST"] = "localhost"
    os.environ["REDIS_PORT"] = "6379"
    os.environ["REDIS_PASSWORD"] = "mock_pass"
