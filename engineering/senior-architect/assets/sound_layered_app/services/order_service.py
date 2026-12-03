from models.order import Order
from repositories.order_repository import OrderRepository


class OrderService:
    def __init__(self, repo: OrderRepository):
        self.repo = repo

    def place(self, order: Order) -> Order:
        return self.repo.save(order)
