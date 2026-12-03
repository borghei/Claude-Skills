from models.order import Order
from services.order_service import OrderService


class OrderController:
    def __init__(self, service: OrderService):
        self.service = service

    def create(self, order: Order) -> Order:
        return self.service.place(order)
