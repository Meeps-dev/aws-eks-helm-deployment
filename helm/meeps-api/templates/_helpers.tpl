{{- define "meeps-api.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "meeps-api.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "meeps-api.apiSelectorLabels" -}}
{{ include "meeps-api.selectorLabels" . }}
app.kubernetes.io/component: api
{{- end -}}

{{- define "meeps-api.labels" -}}
{{ include "meeps-api.selectorLabels" . }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: meeps-platform
environment: {{ .Values.environment | quote }}
{{- end -}}

{{- define "meeps-api.image" -}}
{{- $repository := required "image.repository is required" .Values.image.repository -}}
{{- $digest := required "image.digest is required" .Values.image.digest -}}
{{- if not (regexMatch "^sha256:[a-f0-9]{64}$" $digest) -}}
{{- fail "image.digest must be a valid SHA-256 digest" -}}
{{- end -}}
{{- printf "%s@%s" $repository $digest -}}
{{- end -}}

{{- define "meeps-api.containerConfig" -}}
envFrom:
  - configMapRef:
      name: {{ include "meeps-api.fullname" . }}-config
volumeMounts:
  - name: application-secrets
    mountPath: {{ .Values.secrets.mountPath | quote }}
    readOnly: true
  - name: rds-ca
    mountPath: /mnt/rds-ca
    readOnly: true
  - name: temporary
    mountPath: /tmp
{{- end -}}

{{- define "meeps-api.volumes" -}}
- name: application-secrets
  csi:
    driver: secrets-store.csi.k8s.io
    readOnly: true
    volumeAttributes:
      secretProviderClass: {{ .Values.secrets.providerClassName | quote }}
- name: rds-ca
  configMap:
    name: meeps-rds-ca
- name: temporary
  emptyDir: {}
{{- end -}}
