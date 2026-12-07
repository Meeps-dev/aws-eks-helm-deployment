apiVersion: v1
kind: ServiceAccount
metadata:
  name: aws-load-balancer-controller
  namespace: kube-system
  labels:
    app.kubernetes.io/name: aws-load-balancer-controller
    app.kubernetes.io/part-of: meeps-platform
  annotations:
    eks.amazonaws.com/role-arn: "__LBC_ROLE_ARN__"
    eks.amazonaws.com/sts-regional-endpoints: "true"
