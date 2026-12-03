from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

HealthState = Literal["saludable", "observacion", "enfermo", "tratamiento", "recuperacion", "cuarentena"]
ReminderState = Literal["pendiente", "sonando", "hecho"]
IntervalType = Literal["vacunacion", "desparasitacion", "vitaminas", "selenio"]
Diet = Literal["mantenimiento", "gestacion-temprana", "gestacion-tardia", "lactancia", "engorda"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class HealthStatusData(Strict):
    estado: HealthState
    nota: str = Field(default="", max_length=500)


class IntervalData(Strict):
    dias: int = Field(ge=1, le=3650)


class ReminderCreate(Strict):
    id: UUID = Field(default_factory=uuid4)
    texto: str = Field(min_length=1, max_length=500)
    vence_en: datetime  # con zona horaria (el portal manda ISO en UTC)
    tipo: str = Field(min_length=1, max_length=64)


class ReminderUpdate(Strict):
    estado: ReminderState | None = None
    vence_en: datetime | None = None


class FeedLevel(Strict):
    kg: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    capacidad: Decimal = Field(gt=0, max_digits=10, decimal_places=2)


class Feeds(Strict):
    forraje: FeedLevel
    concentrado: FeedLevel
    mineral: FeedLevel


class PenData(Strict):
    nombre: str = Field(min_length=1, max_length=100)
    animales: int = Field(ge=0, le=100000)
    dieta: Diet
    alimentos: Feeds


class SensorData(Strict):
    nombre: str = Field(min_length=1, max_length=100)
    corral: str = Field(min_length=1, max_length=100)
    litros: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    capacidad: Decimal = Field(gt=0, max_digits=10, decimal_places=2)


class GpsTagData(Strict):
    etiqueta: str = Field(min_length=1, max_length=100)
    codigo: str = Field(min_length=1, max_length=100)


class SheepIdentifier(Strict):
    tipo: Literal["arete", "SINIIGA", "folio"]
    valor: str = Field(min_length=1, max_length=64)


class SheepRequest(Strict):
    sexo: Literal["hembra", "macho"]
    fecha_nacimiento: date | None = None
    raza: str | None = Field(default=None, max_length=100)
    madre_arete: str | None = Field(default=None, max_length=64)
    padre_arete: str | None = Field(default=None, max_length=64)
    identificadores: list[SheepIdentifier] = Field(min_length=1, max_length=3)

    @field_validator("raza", "madre_arete", "padre_arete")
    @classmethod
    def blank_is_none(cls, value):
        return value or None

    @model_validator(mode="after")
    def distinct_types(self):
        types = [identifier.tipo for identifier in self.identificadores]
        if len(set(types)) != len(types):
            raise ValueError("Cada ovino solo puede llevar un identificador de cada tipo")
        return self


class SheepBatch(Strict):
    ovinos: list[SheepRequest] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def no_repeats(self):
        seen = set()
        for sheep in self.ovinos:
            for identifier in sheep.identificadores:
                key = (identifier.tipo, identifier.valor.lower())
                if key in seen:
                    raise ValueError(f"El {identifier.tipo} {identifier.valor} está repetido en la lista")
                seen.add(key)
        return self
