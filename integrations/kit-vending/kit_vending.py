from __future__ import annotations

import argparse
import base64
import ctypes
import hashlib
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


BASE_URL = "https://api2.kit-invest.ru/APIService.svc"
READ_ENDPOINTS = frozenset(
    {
        "GetCompanies",
        "GetVendingMachines",
        "GetVMStates",
        "GetSales",
        "GetEvents",
        "GetGoods",
        "GetIngredients",
        "GetFormulations",
        "GetFormulationById",
        "GetGoodsMatrices",
        "GetGoodsMatrixById",
        "GetVendingMachineRemains",
    }
)
DISCOVERY_ENDPOINTS = ("GetCompanies", "GetVendingMachines", "GetVMStates")
RESULT_ERRORS = {
    1: "неизвестная ошибка сервиса",
    2: "неверная структура JSON",
    3: "ошибка чтения запроса",
    4: "объект Auth отсутствует",
    5: "неверный CompanyId",
    6: "неверный RequestId",
    7: "логин API-пользователя отсутствует",
    8: "подпись запроса отсутствует",
    9: "компания не найдена",
    10: "компания заблокирована",
    11: "API-пользователь не найден",
    12: "API-пользователь заблокирован",
    13: "у API-пользователя нет права на операцию",
    14: "RequestId меньше предыдущего",
    15: "неверная подпись запроса",
}
CRYPTPROTECT_UI_FORBIDDEN = 0x01


class KiTError(RuntimeError):
    """Safe, user-facing integration failure."""


class BytesResponse:
    def __init__(self, value: bytes) -> None:
        self._value = value

    def __enter__(self) -> "BytesResponse":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        return None

    def read(self) -> bytes:
        return self._value


def open_vendor_transport(request: urllib.request.Request, timeout: float) -> BytesResponse:
    endpoint = request.full_url.rsplit("/", 1)[-1]
    if request.full_url != f"{BASE_URL}/{endpoint}" or endpoint not in READ_ENDPOINTS:
        raise KiTError("Запрос заблокирован: разрешены только операции чтения на сервере KiT")
    executable = Path(__file__).with_name("VendorTransport.exe")
    if not executable.exists():
        raise KiTError("Транспорт KiT не собран")
    creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        completed = subprocess.run(
            [str(executable), endpoint],
            input=request.data or b"",
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
            creationflags=creation_flags,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError from exc
    except OSError as exc:
        raise KiTError("Не удалось запустить транспорт KiT") from exc
    if completed.returncode != 0:
        raise KiTError("KiT отклонил сетевой запрос")
    return BytesResponse(completed.stdout)


@dataclass(frozen=True)
class AccessData:
    company_id: int
    user_login: str
    access_phrase: str

    def validate(self) -> None:
        if self.company_id <= 0:
            raise ValueError("CompanyId должен быть положительным числом")
        if not self.user_login.strip():
            raise ValueError("Укажите логин API-пользователя")
        if not self.access_phrase:
            raise ValueError("Укажите пароль API-пользователя")


class DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def default_state_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "CodexBusinessIntegrations" / "KiTVending"
    return Path.home() / "AppData" / "Local" / "CodexBusinessIntegrations" / "KiTVending"


def build_signature(company_id: int, access_phrase: str, request_id: int) -> str:
    plain = f"{company_id}{access_phrase}{request_id}"
    source = plain.encode("mbcs" if os.name == "nt" else "utf-8")
    return hashlib.md5(source).hexdigest().lower()


def _windows_libraries():
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    blob_pointer = ctypes.POINTER(DataBlob)
    crypt32.CryptProtectData.argtypes = [
        blob_pointer,
        wintypes.LPCWSTR,
        blob_pointer,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        blob_pointer,
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        blob_pointer,
        ctypes.POINTER(wintypes.LPWSTR),
        blob_pointer,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        blob_pointer,
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    return crypt32, kernel32


def _blob_from_bytes(value: bytes) -> tuple[DataBlob, ctypes.Array]:
    buffer = ctypes.create_string_buffer(value)
    blob = DataBlob(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    return blob, buffer


def protect_text(value: str) -> bytes:
    if os.name != "nt":
        raise RuntimeError("Для защищённого хранения требуется Windows DPAPI")
    source, source_buffer = _blob_from_bytes(value.encode("utf-8"))
    result = DataBlob()
    crypt32, kernel32 = _windows_libraries()
    ok = crypt32.CryptProtectData(
        ctypes.byref(source),
        "Codex KiT Vending",
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(result),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return base64.b64encode(ctypes.string_at(result.pbData, result.cbData))
    finally:
        kernel32.LocalFree(result.pbData)
        del source_buffer


def unprotect_text(value: bytes) -> str:
    if os.name != "nt":
        raise RuntimeError("Для защищённого хранения требуется Windows DPAPI")
    encrypted = base64.b64decode(value, validate=True)
    source, source_buffer = _blob_from_bytes(encrypted)
    result = DataBlob()
    crypt32, kernel32 = _windows_libraries()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(source),
        None,
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(result),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(result.pbData, result.cbData).decode("utf-8")
    finally:
        kernel32.LocalFree(result.pbData)
        del source_buffer


def save_access_data(value: AccessData, state_dir: Path | None = None) -> Path:
    value.validate()
    target_dir = state_dir or default_state_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    destination = target_dir / "kit-access.dat"
    temporary = target_dir / "kit-access.dat.tmp"
    raw = json.dumps(
        {
            "company_id": value.company_id,
            "user_login": value.user_login.strip(),
            "access_phrase": value.access_phrase,
        },
        ensure_ascii=False,
    )
    temporary.write_bytes(protect_text(raw))
    os.replace(temporary, destination)
    return destination


def load_access_data(state_dir: Path | None = None) -> AccessData:
    source = (state_dir or default_state_dir()) / "kit-access.dat"
    if not source.exists():
        raise KiTError("Доступ KiT ещё не настроен. Запустите окно настройки.")
    try:
        payload = json.loads(unprotect_text(source.read_bytes()))
        value = AccessData(
            company_id=int(payload["company_id"]),
            user_login=str(payload["user_login"]),
            access_phrase=str(payload["access_phrase"]),
        )
        value.validate()
        return value
    except KiTError:
        raise
    except Exception as exc:
        raise KiTError("Не удалось открыть локальные данные доступа KiT") from exc


class RequestIdStore:
    def __init__(self, path: Path, clock_ms: Callable[[], int] | None = None) -> None:
        self.path = path
        self.clock_ms = clock_ms or (lambda: int(time.time() * 1000))
        self._lock = threading.Lock()

    def next(self) -> int:
        with self._lock:
            previous = 0
            if self.path.exists():
                try:
                    previous = int(self.path.read_text(encoding="ascii").strip())
                except (OSError, ValueError):
                    previous = 0
            current = max(self.clock_ms(), previous + 1)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(str(current), encoding="ascii")
            os.replace(temporary, self.path)
            return current


class KiTClient:
    def __init__(
        self,
        access: AccessData,
        request_ids: RequestIdStore | None = None,
        opener: Callable[..., Any] | None = None,
        timeout: float = 90.0,
    ) -> None:
        access.validate()
        self._access = access
        self._request_ids = request_ids or RequestIdStore(default_state_dir() / "request-id.txt")
        self._opener = opener or open_vendor_transport
        self._timeout = timeout

    def request(self, endpoint: str, fields: dict[str, Any] | None = None) -> Any:
        if endpoint not in READ_ENDPOINTS:
            raise KiTError(f"Операция {endpoint!r} запрещена: интеграция работает только на чтение")

        request_id = self._request_ids.next()
        body: dict[str, Any] = dict(fields or {})
        body["Auth"] = {
            "CompanyId": self._access.company_id,
            "RequestId": request_id,
            "UserLogin": self._access.user_login,
            "Sign": build_signature(self._access.company_id, self._access.access_phrase, request_id),
        }
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            f"{BASE_URL}/{endpoint}",
            data=encoded,
            headers={"Accept": "application/json", "Content-Type": "text/plain; charset=utf-8"},
            method="POST",
        )
        try:
            with self._opener(request, timeout=self._timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raise KiTError(f"KiT отклонил запрос (HTTP {exc.code})") from exc
        except urllib.error.URLError as exc:
            raise KiTError("Не удалось подключиться к KiT. Проверьте интернет и адрес сервиса.") from exc
        except TimeoutError as exc:
            raise KiTError("KiT не ответил вовремя") from exc
        except OSError as exc:
            raise KiTError("Ошибка сети при обращении к KiT") from exc

        try:
            payload = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise KiTError("KiT вернул ответ неизвестного формата") from exc
        if isinstance(payload, dict):
            result_code = payload.get("ResultCode")
            if isinstance(result_code, int) and result_code != 0:
                description = RESULT_ERRORS.get(result_code, "неизвестный код результата")
                raise KiTError(f"KiT вернул код {result_code}: {description}")
        return payload

    def discovery(self) -> dict[str, Any]:
        return {endpoint: self.request(endpoint) for endpoint in DISCOVERY_ENDPOINTS}


def count_records(payload: Any) -> int | None:
    if isinstance(payload, list):
        return len(payload)
    if not isinstance(payload, dict):
        return None
    for key in (
        "Data",
        "Result",
        "Items",
        "Companies",
        "VendingMachines",
        "VMStates",
        "GetCompaniesResult",
        "GetVendingMachinesResult",
        "GetVMStatesResult",
    ):
        if key in payload:
            nested = count_records(payload[key])
            if nested is not None:
                return nested
    return None


def safe_discovery_summary(results: dict[str, Any]) -> dict[str, str | int]:
    labels = {
        "GetCompanies": "Компании",
        "GetVendingMachines": "Аппараты",
        "GetVMStates": "Состояния",
    }
    summary: dict[str, str | int] = {}
    for endpoint, payload in results.items():
        count = count_records(payload)
        summary[labels.get(endpoint, endpoint)] = count if count is not None else "ответ получен"
    return summary


def describe_structure(payload: Any, depth: int = 0) -> Any:
    """Return field names and container sizes without returning business values."""
    if depth >= 4:
        return type(payload).__name__
    if isinstance(payload, dict):
        return {str(key): describe_structure(value, depth + 1) for key, value in payload.items()}
    if isinstance(payload, list):
        return {
            "list_count": len(payload),
            "item_shape": describe_structure(payload[0], depth + 1) if payload else "empty",
        }
    return type(payload).__name__


def run_check() -> int:
    try:
        client = KiTClient(load_access_data())
        summary = safe_discovery_summary(client.discovery())
        print("Подключение к KiT успешно.")
        for label, value in summary.items():
            print(f"{label}: {value}")
        return 0
    except (KiTError, ValueError) as exc:
        print(f"Проверка не пройдена: {exc}")
        return 1


def run_structure_check(endpoint: str | None = None) -> int:
    try:
        client = KiTClient(load_access_data(), timeout=90.0)
        selected = (endpoint,) if endpoint else DISCOVERY_ENDPOINTS
        results = {name: client.request(name) for name in selected}
        diagnostics = {}
        for key, value in results.items():
            result_code = value.get("ResultCode") if isinstance(value, dict) else None
            diagnostics[key] = {
                "result_code": result_code if isinstance(result_code, int) else None,
                "shape": describe_structure(value),
            }
        print(json.dumps(diagnostics, ensure_ascii=True))
        return 0
    except (KiTError, ValueError) as exc:
        print(f"Проверка структуры не пройдена: {exc}")
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Безопасное чтение данных KiT Vending")
    parser.add_argument("command", choices=("check", "structure"), help="Проверить доступ и получить сводку")
    parser.add_argument("--endpoint", choices=DISCOVERY_ENDPOINTS, help="Проверить структуру одного ответа")
    args = parser.parse_args()
    if args.command == "check":
        return run_check()
    if args.command == "structure":
        return run_structure_check(args.endpoint)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
