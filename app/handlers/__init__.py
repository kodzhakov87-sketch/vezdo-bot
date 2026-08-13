from aiogram import Router

from app.handlers import admin, client, common, parking, provider, tow_check


def build_root_router() -> Router:
    router = Router(name="root")
    router.include_router(common.router)
    router.include_router(client.router)
    router.include_router(parking.router)
    router.include_router(tow_check.router)
    router.include_router(provider.router)
    router.include_router(admin.router)
    return router
