# KiT Vending — подключение для чтения

Модуль подключает Codex к официальному API KiT Vending. На первом этапе он только читает компании, аппараты, состояния, продажи и справочники. Управление аппаратами и изменение данных заблокированы списком разрешённых операций.

## Первичная настройка

1. В KiT создайте пользователя с правом `API`.
2. Узнайте `CompanyId` вашей компании.
3. Запустите `start-setup.cmd`.
4. Введите `CompanyId`, логин и пароль API-пользователя.
5. Нажмите «Сохранить безопасно» и сообщите Codex: «готово».

Данные доступа сохраняются не в проекте, а в профиле текущего пользователя Windows и защищаются Windows DPAPI. Пароль не нужно отправлять в чат.

## Проверка

```powershell
python .\integrations\kit-vending\kit_vending.py check
```

Проверка выполняет только три операции чтения: `GetCompanies`, `GetVendingMachines`, `GetVMStates`. В консоль выводятся только безопасные итоги, без содержимого запросов и данных доступа.

Для совместимости запрос отправляется небольшим локальным транспортом, собранным из `VendorTransport.cs` по схеме официального C#-примера KiT. И Python-модуль, и транспорт содержат одинаковый жёсткий список операций только для чтения.

## Разрешённые операции

- `GetCompanies`
- `GetVendingMachines`
- `GetVMStates`
- `GetSales`
- `GetEvents`
- `GetGoods`
- `GetIngredients`
- `GetFormulations`
- `GetFormulationById`
- `GetGoodsMatrices`
- `GetGoodsMatrixById`
- `GetVendingMachineRemains`

Официальная документация: <https://vending.kit-invest.ru/Download/API.pdf>
