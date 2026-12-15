from time import sleep

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from shop.services import process_next_payment


class Command(BaseCommand):
    help = "Обрабатывает сохранённые учебные уведомления об оплате."

    def handle(self, *args, **options):
        self.stdout.write("Обработчик оплаты запущен. Ctrl+C — приостановить обработку.")
        try:
            while True:
                close_old_connections()
                event_id = process_next_payment()
                if event_id is None:
                    sleep(0.2)
                else:
                    self.stdout.write(f"Обработано: {event_id}")
        except KeyboardInterrupt:
            self.stdout.write("Обработка остановлена. Очередь сохранена в PostgreSQL.")
