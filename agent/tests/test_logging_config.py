import logging


def test_agent_logging_configuration_is_info_level_and_idempotent():
    from serinder_agent.main import configure_agent_logging

    agent_logger = logging.getLogger("serinder_agent")
    configure_agent_logging()
    configure_agent_logging()

    marked_handlers = [
        handler
        for handler in agent_logger.handlers
        if getattr(handler, "_serinder_agent_handler", False)
    ]
    assert agent_logger.level == logging.INFO
    assert agent_logger.propagate is True
    assert len(marked_handlers) == 1
