from app.common.db import Database
from app.config import get_settings, load_catalog
from app.ex1_orders.orders import OrderService


def make_service(tmp_path) -> OrderService:
    db = Database(f"sqlite:///{tmp_path}/orders.db")
    db.create_all()
    service = OrderService(db, load_catalog(get_settings()))
    service.seed_stock()
    return service
