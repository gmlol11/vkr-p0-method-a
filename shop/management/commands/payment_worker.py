from time import sleep

from django.core.management.base import BaseCommand
from django.db import close_old_connections, transaction

from shop.models import PaymentEvent, PaymentQueueControl
from shop.services import process_next_payment


class Command(BaseCommand):
    help = "Запуск обработчика учебных уведомлений либо управление его паузой."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["run", "pause", "resume", "status"], nargs="?", default="run")

    def handle(self, *args, **options):
        action = options["action"]
        if action == "run":
            self.stdout.write("Обработчик учебных платежей запущен.")
            try:
                while True:
                    close_old_connections()
                    if not process_next_payment():
                        sleep(0.25)
            except KeyboardInterrupt:
                return
        else:
            with transaction.atomic():
                control, _ = PaymentQueueControl.objects.select_for_update().get_or_create(pk=1)
                if action != "status":
                    control.paused = action == "pause"
                    control.save(update_fields=["paused"])
                pending = PaymentEvent.objects.filter(queued=True).count()
            self.stdout.write(f"Пауза: {'да' if control.paused else 'нет'}; в очереди: {pending}.")
