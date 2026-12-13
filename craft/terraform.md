---
id: terraform
вид: основа
применяется: ext=.tf,.tfvars,.tofu; files=.terraform.lock.hcl
покрывает:
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://developer.hashicorp.com/terraform/language/style https://developer.hashicorp.com/terraform/language/backend/s3 https://developer.hashicorp.com/terraform/cli/commands/validate https://developer.hashicorp.com/terraform/language/manage-sensitive-data/write-only https://developer.hashicorp.com/terraform/language/files/dependency-lock https://github.com/opentofu/opentofu/blob/main/website/docs/intro/migration/index.mdx
проверки: terraform fmt -check -recursive || test -n "$(find . -name .terraform.lock.hcl -not -path '*/.terraform/*')" || ! git ls-files | grep -E '(^|/)(\.terraform/|[^/]*\.tfstate)'
---
# Основа: инфраструктура на Terraform

## Коротко

- Состояние — в удалённом бэкенде с блокировкой (S3 с `use_lockfile = true`, GCS, azurerm, HCP Terraform). `*.tfstate*`, `.terraform/`, планы `-out` и `.tfvars` с секретами — в `.gitignore`; `.terraform.lock.hcl` — в гит.
- В корневом модуле `terraform.tf`: `required_version` и `required_providers` с `source` и ограничением `version` (`~> 5.34`). Версии модулей из реестра закреплены.
- Каждая переменная — с `type` и `description`, при особых требованиях — `validation`; секреты — `sensitive = true`, а лучше write-only аргументы (`*_wo`, Terraform ≥ 1.11) и ephemeral-значения.
- Секреты не в `.tfvars` и не в коде: окружение (`TF_VAR_…`, переменные провайдера) или менеджер секретов.
- Только `plan` → просмотр → `apply` того же плана. Переименование — блок `moved`, взятие существующего — блок `import`, не правка state руками.
- Готово, когда: `terraform fmt -check -recursive` и `validate` чисты, state и `.terraform` не в гите, lock-файл в гите.

## Устройство

```
infra/                 # корневой модуль (или envs/<среда>/)
  terraform.tf         # terraform { required_version, required_providers }
  backend.tf           # backend "s3" { … use_lockfile = true }
  providers.tf
  main.tf              # ресурсы и вызовы модулей
  variables.tf         # type, description, validation, sensitive
  outputs.tf           # description (+ sensitive)
  .terraform.lock.hcl  # в гит
  modules/<имя>/       # свои модули: main.tf, variables.tf, outputs.tf
```

- Модуль — группа связанных ресурсов (сеть, приложение), не обёртка над одним ресурсом.
- Среды — отдельные корневые модули или отдельные состояния, не `count`-переключатели в одном.
- Lock-файл меняет `terraform init -upgrade`; изменения — смотри и коммить.
- DynamoDB-блокировка в S3 устарела — `use_lockfile = true`. `force-unlock` — только если точно никто не работает.
- Имена — существительные через `_`, без типа: `aws_instance.web`.
- OpenTofu совместим с конфигурациями Terraform (`tofu init/plan/apply`, плюс файлы `.tofu`). Переход — с резервной копией state.

## Запрещено

- Локальный `terraform.tfstate` для общей инфраструктуры; state, `.terraform/`, `*.tfplan` в гите.
- Провайдеры без `version`, корневой модуль без `required_version`.
- Секреты в `.tf`/`.tfvars` в репозитории; секрет в `output` без `sensitive`.
- `apply -auto-approve` без просмотренного плана; правки руками в консоли облака.
- `terraform state rm/mv` там, где хватает блоков `moved`/`import`.
- `local-exec` там, где есть ресурс или источник данных провайдера.

## Частые ошибки

- Переименование или перенос в модуль без `moved` — план «удалить и создать».
- `sensitive` — не шифрование: значение лежит в state открытым, защищай сам state.
- `count` по списку разных объектов — удаление элемента сдвигает индексы; для них — `for_each` по ключам.
- `validate` требует `init`; в CI — `init -backend=false`, затем `validate`.
- Lock-файл без хешей других ОС: `terraform providers lock -platform=linux_amd64 -platform=darwin_arm64`.

## Готово, когда

- проверки проходят;
- в каждой папке с `.terraform.lock.hcl` чисты `terraform init -backend=false -input=false -lockfile=readonly && terraform validate` (нужна сеть: качает провайдеры);
- бэкенд удалённый с блокировкой, версии ограничены;
- у переменных `type`/`description`, секреты `sensitive` и не в репозитории;
- `terraform plan` показывает ожидаемое, без лишних замен.
