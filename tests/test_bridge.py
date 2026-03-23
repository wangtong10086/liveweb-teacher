from teacher.bridge.task_registry import TaskRegistryBridge


def test_list_supported_templates_excludes_weather_and_openlibrary():
    bridge = TaskRegistryBridge()
    names = bridge.list_supported_templates()
    assert names
    assert not any(name.startswith("weather_") for name in names)
    assert not any(name.startswith("openlibrary_") for name in names)
