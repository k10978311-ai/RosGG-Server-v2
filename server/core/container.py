"""In-process service registry. Does not import ros_server."""


class ServiceContainer:
    def __init__(self):
        self._services = {}

    def register(self, name, obj):
        self._services[name] = obj

    def get(self, name):
        return self._services[name]
