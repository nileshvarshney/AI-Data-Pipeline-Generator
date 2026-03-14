from dataclasses import dataclass


@dataclass(slots=True)
class ServiceMetadata:
    service_name: str
    version: str = "0.1.0"
