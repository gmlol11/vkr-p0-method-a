import math
import re
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from time import perf_counter, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import Client
from django.urls import reverse

from shop.models import Order, OrderItem, Product, User


SITE = "http://localhost:8000"
SKUS = ["P2-WARM", *(f"P2-R{number:02d}" for number in range(1, 11))]
CONTACTS = {"recipient": "Покупатель P2", "phone": "+79990000001", "address": "Тестоград, стенд P2"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@transaction.atomic
def prepare_groups():
    if Product.objects.filter(sku__in=SKUS).exists() or User.objects.filter(email__endswith="@load.p2.example.test").exists():
        raise CommandError("Набор прогона уже существует. Перед новым прогоном сбросьте отдельную учебную базу.")
    sample = Product.objects.filter(sku="P-A").first()
    if not sample:
        raise CommandError("Сначала загрузите F0 в отдельную учебную базу.")

    groups = []
    for group_index, sku in enumerate(SKUS):
        product = Product.objects.create(sku=sku, name=sku, description="Товар учебного прогона P2",
                                         image=sample.image.name, price=Decimal("100.00"), stock=0, stock_w2=1)
        requests = []
        for buyer_index in range(2 if group_index == 0 else 8):
            email = f"g{group_index}-b{buyer_index}@load.p2.example.test"
            buyer = User.objects.create_user(email=email)
            client = Client(HTTP_HOST="localhost")
            client.force_login(buyer)
            added = client.post(reverse("cart_add", args=[product.pk]), {"quantity": 1})
            checkout = client.get(reverse("checkout"))
            quote = re.search(rb'name="quote" value="([^"]+)"', checkout.content)
            csrf = re.search(rb'name="csrfmiddlewaretoken" value="([^"]+)"', checkout.content)
            if added.status_code != 302 or checkout.status_code != 200 or not quote or not csrf:
                raise CommandError(f"Не удалось подготовить корзину и форму: {email}, {sku}.")
            cookie = "; ".join(f"{name}={client.cookies[name].value}" for name in
                               (settings.SESSION_COOKIE_NAME, settings.CSRF_COOKIE_NAME))
            body = urlencode({**CONTACTS, "quote": quote[1].decode(), "csrfmiddlewaretoken": csrf[1].decode()}).encode()
            requests.append((email, cookie, body))
        groups.append(requests)
    return groups


def submit_checkout(barrier, payload):
    email, cookie, body = payload
    opener = build_opener(ProxyHandler({}), NoRedirect())
    request = Request(SITE + reverse("checkout"), data=body, headers={
        "Cookie": cookie, "Origin": SITE, "Content-Type": "application/x-www-form-urlencoded",
    })
    barrier.wait(timeout=10)
    start = perf_counter()
    try:
        try:
            response = opener.open(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            content = response.read()
            elapsed = (perf_counter() - start) * 1000
            location = response.headers.get("Location", "")
            if response.code == 302 and re.fullmatch(r"/orders/[\da-f-]{36}/", location):
                return "accepted", elapsed, email
            if response.code == 409 and b'data-checkout-result="insufficient-stock"' in content:
                return "refused", elapsed, email
            return f"HTTP {response.code} {location}", elapsed, email
    except OSError as error:
        return str(error), (perf_counter() - start) * 1000, email


def run_window(pool, groups, start):
    batches = []
    for index, group in enumerate(groups):
        barrier = Barrier(len(group) + 1)
        futures = [pool.submit(submit_checkout, barrier, payload) for payload in group]
        sleep(max(0, start + index * 3 - perf_counter()))
        barrier.wait(timeout=10)
        batches.append(futures)
    sleep(max(0, start + len(groups) * 3 - perf_counter()))
    return [[future.result() for future in batch] for batch in batches]


class Command(BaseCommand):
    help = "Подготовить независимые сеансы и измерить подтверждение оформления P2 в локальной учебной копии."

    def add_arguments(self, parser):
        parser.add_argument("--confirm-isolated", action="store_true", help="Подтверждение работы с отдельной учебной базой.")

    def handle(self, *args, **options):
        if not options["confirm_isolated"]:
            raise CommandError("Требуется отдельная учебная база и флаг --confirm-isolated.")
        groups = prepare_groups()
        self.stdout.write("Подготовлены 11 товаров и 82 независимых сеанса. Прогрев: 3 с; основное окно: 30 с.")
        with ThreadPoolExecutor(max_workers=82) as pool:
            warmup = run_window(pool, groups[:1], perf_counter() + 0.2)
            measured = run_window(pool, groups[1:], perf_counter() + 0.2)

        valid = True
        for index, (sku, batch) in enumerate(zip(SKUS, warmup + measured, strict=True)):
            accepted = sum(result == "accepted" for result, _, _ in batch)
            refused = sum(result == "refused" for result, _, _ in batch)
            product = Product.objects.get(sku=sku)
            inventory = (product.stock, product.reserved, product.stock_w2, product.reserved_w2)
            lines = list(OrderItem.objects.filter(product=product).select_related("order"))
            allocations = [(line.quantity, line.quantity_w2, line.order.status) for line in lines]
            group_ok = (accepted, refused) == (1, 1 if index == 0 else 7) and inventory == (0, 0, 1, 1) and allocations == [(1, 1, Order.Status.PENDING)]
            valid = valid and group_ok
            self.stdout.write(f"{sku}: приняты {accepted}, отказы {refused}, H1/R1/H2/R2={inventory}{' — ОК' if group_ok else ' — ошибка'}")
            for status, elapsed, email in batch:
                if status not in {"accepted", "refused"}:
                    self.stdout.write(f"  {email}: {status} ({elapsed:.1f} мс)")
        main_results = [result for batch in measured for result in batch]
        samples = sorted(elapsed for _, elapsed, _ in main_results)
        p95 = samples[math.ceil(0.95 * len(samples)) - 1]
        errors = sum(status not in {"accepted", "refused"} for status, _, _ in main_results)
        self.stdout.write(f"Основное окно: {len(samples)} ответов, p95={p95:.1f} мс, технических/неожиданных ответов: {errors}.")
        if not valid or errors or p95 > 1500:
            raise CommandError("Порог P2 не пройден.")
