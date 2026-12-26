from app.bootstrap.worker_main import precision_to_load


def test_a_task_without_a_precision_uses_the_servers_configured_one():
    assert precision_to_load(None, "float32") == "float32"
    assert precision_to_load(None, "checkpoint") == "checkpoint"


def test_an_explicit_precision_wins_even_when_it_is_checkpoint():
    assert precision_to_load("bfloat16", "float32") == "bfloat16"
    assert precision_to_load("checkpoint", "float32") == "checkpoint"
