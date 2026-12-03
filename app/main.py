from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings
from app.routes.health_events import router as health_events_router
from app.routes.animals import router as animals_router
from app.routes.ranches import router as ranches_router
from app.routes.auth import router as auth_router
from app.routes.health import router as health_router
from app.routes.weanings import router as weanings_router
from app.routes.removals import router as removals_router
from app.routes.weights import router as weights_router
from app.routes.weaning import router as weaning_router
from app.routes.almacenaje import router as almacenaje_router
from app.routes.aretes_gps import router as aretes_gps_router
from app.routes.publico import router as publico_router
from app.routes.recordatorios import router as recordatorios_router
from app.routes.salud_animal import router as salud_animal_router
from app.routes.solicitudes_ovinos import router as solicitudes_ovinos_router
from app.services.weaning import weaning_lifespan

app = FastAPI(title="OVIUM API", lifespan=weaning_lifespan)
app.state.settings = Settings()
if app.state.settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app.state.settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
app.include_router(health_router)
app.include_router(health_events_router)
app.include_router(auth_router)
app.include_router(ranches_router)
app.include_router(animals_router)
app.include_router(weanings_router)
app.include_router(removals_router)
app.include_router(weights_router)
app.include_router(weaning_router)
app.include_router(salud_animal_router)
app.include_router(recordatorios_router)
app.include_router(almacenaje_router)
app.include_router(aretes_gps_router)
app.include_router(publico_router)
app.include_router(solicitudes_ovinos_router)
