---
id: kubernetes
вид: основа
применяется: files=kustomization.yaml,kustomization.yml,Chart.yaml; code=(?m)^kind: Deployment|(?m)^kind: StatefulSet|(?m)^kind: DaemonSet|(?m)^kind: CronJob|(?m)^apiVersion: apps/v1
покрывает:
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 (kubeconform 0.8.0, kustomize 5.8.1, helm 4.3.3; без кластера) только на Linux в облаке, macOS не проверено — docs/runs/craft-check-2026-12.md
источники: https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/ https://kubernetes.io/docs/concepts/workloads/pods/probes/ https://kubernetes.io/docs/concepts/security/pod-security-standards/ https://kubernetes.io/docs/concepts/security/secrets-good-practices/ https://kubernetes.io/docs/concepts/overview/working-with-objects/common-labels/ https://kubernetes.io/docs/tasks/run-application/configure-pdb/ https://kubernetes.io/docs/concepts/workloads/controllers/deployment/ https://raw.githubusercontent.com/yannh/kubeconform/master/Readme.md
проверки: ! grep -rInE "^[[:space:]-]*image:[[:space:]]*[\"']?[^\"'[:space:]]+:latest([\"'[:space:]@]|$)" --include=*.y*ml --exclude-dir=node_modules --exclude-dir=.git . || ! grep -rInE "^[[:space:]-]*image:[[:space:]]*[\"']?[a-z0-9./_-]+[\"']?[[:space:]]*$" --include=*.y*ml --exclude-dir=node_modules --exclude-dir=.git . || ! grep -rInE "^[[:space:]]*(privileged|allowPrivilegeEscalation|hostNetwork|hostPID|hostIPC):[[:space:]]*true" --include=*.y*ml --exclude-dir=node_modules --exclude-dir=.git . || ! grep -rlE "^kind:[[:space:]]*Secret[[:space:]]*$" --include=*.y*ml --exclude-dir=templates --exclude-dir=node_modules --exclude-dir=.git . || find . -name .git -prune -o \( -name 'kustomization.y*ml' -o -name Chart.yaml \) -exec sh -c 'f=$(mktemp); for x; do d=${x%/*}; case $x in *Chart.yaml) helm lint --quiet "$d" > /dev/null && helm template "$d";; *) kubectl kustomize "$d";; esac > "$f" && kubeconform -strict -ignore-missing-schemas - < "$f" && continue; echo "✗ $d"; exit 1; done' sh {} + || find . -name .git -prune -o -name node_modules -prune -o -name templates -prune -o -name '*.y*ml' -exec sh -c 'for m; do for x in "${m%/*}"/kustomization.y*ml "${m%/*}"/Chart.yaml; do [ -e "$x" ] && continue 2; done; grep -q "^kind:" "$m" && printf "%s\0" "$m"; done' sh {} + | xargs -0 -r kubeconform -strict -ignore-missing-schemas
---
# Основа: манифесты Kubernetes (kustomize, Helm)

## Коротко

- У каждого контейнера — `resources.requests` (cpu, memory) и `limits.memory` (превысил — `OOMKilled`).
- Пробы: `readinessProbe` — когда давать трафик, `livenessProbe` — только на настоящий тупик, `startupProbe` — для медленного старта.
- `securityContext` (профиль Restricted): `runAsNonRoot: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, `seccompProfile.type: RuntimeDefault`; плюс `readOnlyRootFilesystem: true`.
- Образ — по точному тегу или digest, не `:latest` и не без тега.
- Secret в гите открытым текстом (base64 — не шифрование) нельзя: менеджер секретов, SealedSecret/SOPS или `secretGenerator` из файла вне гита. Настройки — ConfigMap.
- Метки `app.kubernetes.io/*` (`name`, `instance`, `version`, `part-of`…); свой `namespace`; PodDisruptionBudget при `replicas` > 1; корректное завершение по SIGTERM.
- Готово, когда: проверки заголовка чисты, `kubectl apply --dry-run=server` на кластере проходит.

## Устройство

```
deploy/
  base/        kustomization.yaml, deployment.yaml, service.yaml, configmap.yaml, pdb.yaml
  overlays/    dev/, prod/ — kustomization.yaml с патчами (реплики, ресурсы, образ)
```
Helm (`Chart.yaml`, `templates/`) — пакет для чужих установок, своё — kustomize. Одно из двух.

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
- Состояние (база, очередь) — StatefulSet с PVC или внешний сервис.

## Запрещено

- `privileged: true`, `hostNetwork`/`hostPID`/`hostIPC`, `allowPrivilegeEscalation: true`, `runAsUser: 0` без строки в `route/craft-deviations.md`.
- `kind: Secret` с `data:`/`stringData:` в гите; пароли в ConfigMap и `env.value`.
- Ручной `kubectl edit` вместо правки манифеста.

## Частые ошибки

- Liveness проверяет базу и соседей, а не тупик процесса — каскад перезапусков.
- Нет `startupProbe` у медленного старта — liveness убивает под раньше готовности.
- `readOnlyRootFilesystem` без `emptyDir` на `/tmp` — сбой записи.
- Тесный `limits.cpu` — троттлинг.
- PDB с `minAvailable` = числу реплик — узел не дренируется.
- Метка `version` в `selector` Deployment (неизменяем) — релиз не применится.
- `helm create` даёт тест-под `image: busybox` без тега: тег или убрать `templates/tests/`.
- kubeconform без `-strict` пропускает опечатки в полях; CRD без схем идут непроверенными (`-ignore-missing-schemas`). Схемы — по сети.

## Готово, когда

- проверки из заголовка проходят (в них kustomize, `helm lint`/`helm template` и kubeconform);
- на тестовом кластере rollout завершается, `kubectl delete pod` не даёт ошибок клиентам.
