from models.order import Order


class OrderRepository:
    def save(self, order: Order) -> Order:
        return order
