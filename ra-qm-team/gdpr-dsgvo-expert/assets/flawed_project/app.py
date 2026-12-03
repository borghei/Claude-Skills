import logging

logger = logging.getLogger(__name__)
db_password = "S3cretPassw0rd!"  # sample fixture: fake value
retention_days = None
retention = never


def signup(email, phone):
    logger.info("signup email=%s phone=%s", email, phone)


patient_diagnosis = "type 2 diabetes"
customer_email = "maria.schmidt@gmail-example.de"
card = "4111 1111 1111 1111"
iban = "DE89 3704 0044 0532 0130 00"
client_ip = "93.184.216.34"
# TODO: delete user data when the account is closed
