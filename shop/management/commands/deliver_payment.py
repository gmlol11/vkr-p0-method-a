from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.http import Http404

from shop.models import PaymentEvent
from shop.services import enqueue_payment


class Command(BaseCommand):
    help = "Ставит учебное уведомление в очередь или повторяет доставку. Реальных платежей нет."

    def add_arguments(self, parser):
        parser.add_argument("order_number", type=UUID)
        parser.add_argument("event_id", type=UUID)
        parser.add_argument("outcome", choices=PaymentEvent.Outcome.values)

    def handle(self, *args, **options):
        try:
            result = enqueue_payment(options["order_number"], options["event_id"], options["outcome"])
        except Http404 as exc:
            raise CommandError("Заказ не найден.") from exc
        if result == "conflict":
            raise CommandError("conflict: этот идентификатор уже использован с другими данными.")
        self.stdout.write({
            "queued": "queued: уведомление сохранено и ожидает обработчика.",
            "duplicate": "duplicate: событие уже получено; изменений нет.",
            "closed": "closed: оплата закрыта; финансовый результат не изменён.",
        }[result])
