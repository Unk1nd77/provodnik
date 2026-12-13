---
id: kubernetes
вид: основа
применяется: files=kustomization.yaml,kustomization.yml,Chart.yaml; code=(?m)^kind: Deployment|(?m)^kind: StatefulSet|(?m)^kind: DaemonSet|(?m)^kind: CronJob|(?m)^apiVersion: apps/v1
покрывает:
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/ https://kubernetes.io/docs/concepts/workloads/pods/probes/ https://kubernetes.io/docs/concepts/security/pod-security-standards/ https://kubernetes.io/docs/concepts/security/secrets-good-practices/ https://kubernetes.io/docs/concepts/overview/working-with-objects/common-labels/ https://kubernetes.io/docs/tasks/run-application/configure-pdb/ https://kubernetes.io/docs/concepts/workloads/controllers/deployment/
проверки: ! grep -rInE "^[[:space:]-]*image:[[:space:]]*[\"']?[^\"'[:space:]]+:latest([\"'[:space:]@]|$)" --include=*.y*ml --exclude-dir=node_modules --exclude-dir=.git . || ! grep -rInE "^[[:space:]-]*image:[[:space:]]*[\"']?[a-z0-9./_-]+[\"']?[[:space:]]*$" --include=*.y*ml --exclude-dir=node_modules --exclude-dir=.git . || ! grep -rInE "^[[:space:]]*(privileged|allowPrivilegeEscalation|hostNetwork|hostPID|hostIPC):[[:space:]]*true" --include=*.y*ml --exclude-dir=node_modules --exclude-dir=.git . || ! grep -rlE "^kind:[[:space:]]*Secret[[:space:]]*$" --include=*.y*ml --exclude-dir=templates --exclude-dir=node_modules --exclude-dir=.git . || if command -v kubeconform >/dev/null 2>&1; then grep -rlE "^kind:" --include=*.yaml --include=*.yml --exclude-dir=templates --exclude-dir=overlays --exclude-dir=node_modules --exclude-dir=.git . | xargs -r kubeconform -strict -summary -ignore-missing-schemas -skip Kustomization,Component; fi
---
# Основа: манифесты Kubernetes (kustomize, Helm)

## Коротко

- У каждого контейнера — `resources.requests` (cpu, memory) и `limits.memory` (превысил — ядро может убить: `OOMKilled`).
- Пробы: `readinessProbe` — когда давать трафик, `livenessProbe` — только на настоящий тупик, `startupProbe` — для медленного старта.
- `securityContext` (профиль Restricted): `runAsNonRoot: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, `seccompProfile.type: RuntimeDefault`; плюс `readOnlyRootFilesystem: true`.
- Образ — по точному тегу или digest, не `:latest` и не без тега.
- Secret в гите открытым текстом (base64 — не шифрование) нельзя: менеджер секретов, SealedSecret/SOPS или `secretGenerator` из файла вне гита. Настройки — ConfigMap.
- Метки `app.kubernetes.io/*` (`name`, `instance`, `version`, `part-of`…); свой `namespace`; PodDisruptionBudget при `replicas` > 1; корректное завершение по SIGTERM.
- Готово, когда: `kubectl kustomize`/`helm template` собирают манифесты, проверки из заголовка чисты, `kubectl apply --dry-run=server` на кластере проходит.

## Устройство

```
deploy/
  base/        kustomization.yaml, deployment.yaml, service.yaml, configmap.yaml, pdb.yaml
  overlays/    dev/, prod/ — kustomization.yaml с патчами (реплики, ресурсы, образ)
```
Helm (`Chart.yaml`, `values.yaml`, `templates/`) — для пакета чужим установкам; своё приложение — проще kustomize. Одно из двух.

```yaml
spec:
  replicas: 2
  template:
    metadata:
      labels: {app.kubernetes.io/name: api, app.kubernetes.io/part-of: shop}
    spec:
      terminationGracePeriodSeconds: 30
      securityContext:
        runAsNonRoot: true
        seccompProfile: {type: RuntimeDefault}
      containers:
        - name: api
          image: ghcr.io/acme/api:1.4.2
          ports: [{name: http, containerPort: 8080}]
          resources:
            requests: {cpu: 100m, memory: 256Mi}
            limits: {memory: 256Mi}
          readinessProbe: {httpGet: {path: /ready, port: http}}
          livenessProbe: {httpGet: {path: /healthz, port: http}}
          startupProbe: {httpGet: {path: /healthz, port: http}, failureThreshold: 30}
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities: {drop: ["ALL"]}
          volumeMounts: [{name: tmp, mountPath: /tmp}]
      volumes: [{name: tmp, emptyDir: {}}]
```

- По SIGTERM: не принимать новое, доделать текущее, выйти до `terminationGracePeriodSeconds`. Процесс — PID 1 в exec-форме (см. `docker`).
- Состояние (база, очередь) — StatefulSet с PVC или управляемый сервис.

## Запрещено

- `image: …:latest`, образ без тега.
- `privileged: true`, `hostNetwork`/`hostPID`/`hostIPC`, `allowPrivilegeEscalation: true`, `runAsUser: 0` без строки в `route/craft-deviations.md`.
- `kind: Secret` с `data:`/`stringData:` в гите; пароли в ConfigMap и `env.value`.
- Ручной `kubectl edit` на кластере вместо правки манифеста.

## Частые ошибки

- Liveness проверяет базу и соседние сервисы, а не тупик самого процесса — перезапуски под нагрузкой, каскадный сбой.
- Нет `startupProbe` у медленного старта — liveness убивает под до готовности.
- `readOnlyRootFilesystem` без `emptyDir` для `/tmp` — сбой записи.
- Маленький `limits.cpu` — троттлинг, рост задержек.
- PDB с `minAvailable`, равным числу реплик, — узел не дренируется.
- Схему (`containerPort: "8080"`, опечатка в имени поля) grep и `kubectl kustomize` не ловят — только `kubeconform -strict`. Он качает схемы с `raw.githubusercontent.com` (без сети — «failed downloading schema»); патчи `overlays/` — неполные объекты, их проверка обходит.
- Метка `version` в `selector` Deployment (он неизменяем) — релиз не применится.

## Готово, когда

- `kubectl kustomize deploy/overlays/prod` или `helm lint` + `helm template` без ошибок;
- оверлей проходит схему: `kubectl kustomize deploy/overlays/prod | kubeconform -strict -summary -`;
- проверки из заголовка проходят;
- на тестовом кластере rollout завершается, `kubectl delete pod` не даёт ошибок клиентам.
