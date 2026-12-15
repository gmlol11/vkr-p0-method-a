import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
from http.client import HTTPConnection, HTTPException
from http.cookies import SimpleCookie
from importlib import import_module
from math import ceil
from threading import Barrier, BrokenBarrierError
from time import monotonic, sleep
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import login
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.http import HttpRequest
from django.urls import reverse

from shop.cart import CART_KEY
from shop.models import Order, OrderLine, Product, User

CONTACTS = {"recipient": "Покупатель P2", "phone": "+79990000001", "address": "Учебный адрес"}


@dataclass(frozen=True)
class CheckoutRequest:
    cookie: str
    csrf: str
    body: bytes


@transaction.atomic
def prepare_groups():
    skus = ["P2-WARM", *[f"P2-R{number:02}" for number in range(1, 11)]]
    if Product.objects.filter(sku__in=skus).exists():
        raise CommandError("Товары нагрузки уже существуют. Сбросьте отдельную учебную копию перед замером.")
    sample = Product.objects.filter(sku="P-A").first()
    if sample is None:
        raise CommandError("Сначала загрузите F0 в отдельную учебную копию.")

    products = Product.objects.bulk_create([
        Product(sku=sku, seller_id=sample.seller_id, name=sku, description="Учебная нагрузка P2", image=sample.image.name,
                price=Decimal("100.00"), stock=0, stock_w2=1) for sku in skus
    ])
    session_store = import_module(settings.SESSION_ENGINE).SessionStore
    groups = []
    for index, product in enumerate(products):
        users = [User(email=f"{product.sku.lower()}-{number}@load.p2.example.test")
                 for number in range(2 if index == 0 else 8)]
        for user in users:
            user.set_unusable_password()
        User.objects.bulk_create(users)
        session_keys = []
        for user in users:
            request = HttpRequest()
            request.session = session_store()
            request.session[CART_KEY] = {str(product.pk): 1}
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            request.session.save()
            session_keys.append(request.session.session_key)
        groups.append((product, session_keys))
    return groups


def prepare_checkout(port, path, session_key):
    connection = HTTPConnection("127.0.0.1", port, timeout=6)
    cookie = f"{settings.SESSION_COOKIE_NAME}={session_key}"
    try:
        connection.request("GET", path, headers={"Cookie": cookie})
        response = connection.getresponse()
        html = response.read().decode("utf-8")
        quote = re.search(r'name="quote" value="([^"]+)"', html)
        cookies = SimpleCookie()
        for name, value in response.getheaders():
            if name.lower() == "set-cookie":
                cookies.load(value)
        csrf = cookies.get(settings.CSRF_COOKIE_NAME)
        if response.status != 200 or not quote or csrf is None:
            raise CommandError(f"Не удалось открыть подготовленное оформление: HTTP {response.status}.")
        body = urlencode({**CONTACTS, "quote": quote.group(1)}).encode("ascii")
        return CheckoutRequest(f"{cookie}; {settings.CSRF_COOKIE_NAME}={csrf.value}", csrf.value, body)
    finally:
        connection.close()


def submit_checkout(port, path, request, barrier):
    connection = HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        barrier.wait(timeout=3)
        started = monotonic()
        connection.request("POST", path, body=request.body, headers={
            "Cookie": request.cookie, "X-CSRFToken": request.csrf,
            "Content-Type": "application/x-www-form-urlencoded",
        })
        response = connection.getresponse()
        response.read()
        elapsed = (monotonic() - started) * 1000
        if response.status == 302 and (response.getheader("Location") or "").startswith(reverse("orders")):
            return "accepted", elapsed
        if response.status == 200 and response.getheader("X-Checkout-Result") == "insufficient-stock":
            return "refused", elapsed
        return f"HTTP {response.status} (неожиданно)", elapsed
    except (OSError, HTTPException, BrokenBarrierError) as exc:
        return type(exc).__name__, None
    finally:
        connection.close()


def valid_stock(product):
    product.refresh_from_db()
    lines = list(OrderLine.objects.filter(product=product).select_related("order"))
    return (
        (product.stock, product.reserved, product.stock_w2, product.reserved_w2) == (0, 0, 1, 1)
        and len(lines) == 1 and lines[0].quantity == lines[0].allocated_w2 == 1
        and lines[0].order.status == Order.Status.PENDING and lines[0].order.paid_amount == 0
    )


class Command(BaseCommand):
    help = "Готовит независимые учебные сеансы и измеряет P2 через работающий локальный сервер."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Создать учебные товары, аккаунты и сеансы.")
        parser.add_argument("--port", type=int, default=8000)

    def handle(self, *args, **options):
        if not options["yes"]:
            raise CommandError("Запускайте только в отдельной учебной копии. Для подтверждения добавьте --yes.")
        port = options["port"]
        path = reverse("checkout")
        groups = prepare_groups()
        try:
            prepared = [(product, [prepare_checkout(port, path, key) for key in keys]) for product, keys in groups]
        except (OSError, HTTPException) as exc:
            raise CommandError(f"Локальный сервер недоступен: {exc}") from exc

        def submit_group(pool, requests):
            barrier = Barrier(len(requests))
            return [pool.submit(submit_checkout, port, path, request, barrier) for request in requests]

        self.stdout.write("Прогрев: 2 сеанса, 3 секунды. Затем 10 групп за 30 секунд.")
        with ThreadPoolExecutor(max_workers=82) as pool:
            warm_end = monotonic() + 3
            warm_jobs = submit_group(pool, prepared[0][1])
            sleep(max(0, warm_end - monotonic()))
            window_start = monotonic()
            group_jobs = []
            for index, (product, requests) in enumerate(prepared[1:]):
                sleep(max(0, window_start + 3 * index - monotonic()))
                group_jobs.append((product, submit_group(pool, requests)))
            sleep(max(0, window_start + 30 - monotonic()))
            results = [(prepared[0][0], [job.result() for job in warm_jobs])]
            results.extend((product, [job.result() for job in jobs]) for product, jobs in group_jobs)

        stock_ok = True
        for product, responses in results:
            outcomes = [outcome for outcome, elapsed in responses]
            group_ok = outcomes.count("accepted") == 1 and outcomes.count("refused") == len(outcomes) - 1
            inventory_ok = valid_stock(product)
            stock_ok = stock_ok and group_ok and inventory_ok
            self.stdout.write(f"{product.sku}: {', '.join(outcomes)}; склад {'OK' if inventory_ok else 'ошибка'}")
        main = [response for product, responses in results[1:] for response in responses]
        latencies = sorted(elapsed for outcome, elapsed in main if elapsed is not None)
        errors = sum(outcome not in {"accepted", "refused"} for outcome, elapsed in main)
        p95 = latencies[ceil(0.95 * len(latencies)) - 1] if len(latencies) == 80 else None
        p95_text = f"{p95:.1f} мс" if p95 is not None else "нет полного набора замеров"
        self.stdout.write(f"Основное окно: {len(main)} ответов, технических ошибок: {errors}, p95: {p95_text}.")
        if errors or not stock_ok or p95 is None or p95 > 1500:
            raise CommandError("Критерии P2 не выполнены.")
