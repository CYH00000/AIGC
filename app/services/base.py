from abc import ABC, abstractmethod


class BaseTextService(ABC):
    @abstractmethod
    def generate(self, prompt: str, system_prompt: str = None, **kwargs) -> str:
        pass


class BaseImageService(ABC):
    @abstractmethod
    def generate(self, prompt: str, **kwargs) -> str:
        pass


class BaseVideoService(ABC):
    @abstractmethod
    def generate(self, prompt: str, **kwargs) -> str:
        pass

    @abstractmethod
    def check_status(self, task_id: str) -> dict:
        pass
