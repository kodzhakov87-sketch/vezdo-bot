from aiogram.fsm.state import State, StatesGroup


class ClientRequestFlow(StatesGroup):
    category = State()
    description = State()
    media = State()
    area = State()
    custom_area = State()
    desired_date = State()
    time_slot = State()
    budget = State()
    budget_amount = State()
    materials = State()
    payment = State()
    contact = State()
    preview = State()


class ProviderRegistrationFlow(StatesGroup):
    full_name = State()
    phone = State()
    categories = State()
    experience = State()
    payment_methods = State()
    verification_method = State()
    preview = State()


class OfferFlow(StatesGroup):
    price_type = State()
    amount = State()
    available_time = State()
    materials = State()
    comment = State()
    preview = State()


class ExactAddressFlow(StatesGroup):
    address = State()


class CompletionFlow(StatesGroup):
    labor_amount = State()
    materials_amount = State()
    comment = State()


class CommissionPaymentFlow(StatesGroup):
    amount = State()
    method = State()
    proof = State()


class ClarificationFlow(StatesGroup):
    response = State()


class OfferQuestionFlow(StatesGroup):
    question = State()


class ParkingRequestFlow(StatesGroup):
    sign_photo = State()
    plate_number = State()
    hours = State()
    custom_hours = State()
    preview = State()


class ParkingPaymentFlow(StatesGroup):
    proof = State()


class ParkingPaymentDetailsFlow(StatesGroup):
    text = State()


class ParkingQuoteFlow(StatesGroup):
    amount = State()


class ParkingActivationFlow(StatesGroup):
    expires_at = State()
    confirmation = State()


class TowCheckFlow(StatesGroup):
    plate_number = State()
    vehicle_description = State()
    last_seen_location = State()
    last_seen_at = State()
    preview = State()


class TowAdminResultFlow(StatesGroup):
    location = State()
    phone = State()
    instructions = State()


class TowAdminClarificationFlow(StatesGroup):
    question = State()


class TowClientClarificationFlow(StatesGroup):
    response = State()
