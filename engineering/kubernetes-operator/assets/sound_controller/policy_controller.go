package controllers

import (
    "context"
    "fmt"
    "time"

    apierrors "k8s.io/apimachinery/pkg/api/errors"
    "k8s.io/apimachinery/pkg/api/meta"
    metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
    "k8s.io/apimachinery/pkg/runtime"
    ctrl "sigs.k8s.io/controller-runtime"
    "sigs.k8s.io/controller-runtime/pkg/builder"
    "sigs.k8s.io/controller-runtime/pkg/client"
    "sigs.k8s.io/controller-runtime/pkg/controller/controllerutil"
    "sigs.k8s.io/controller-runtime/pkg/log"
    "sigs.k8s.io/controller-runtime/pkg/predicate"

    examplev1alpha1 "github.com/your-org/db-operator/api/v1alpha1"
)

const pFinalizer = "example.com/finalizer"

type PolicyReconciler struct {
    client.Client
    Scheme *runtime.Scheme
}

// +kubebuilder:rbac:groups=example.com,resources=policies,verbs=get;list;watch;create;update;patch;delete
// +kubebuilder:rbac:groups=example.com,resources=policies/status,verbs=get;update;patch
// +kubebuilder:rbac:groups=example.com,resources=policies/finalizers,verbs=update

func (r *PolicyReconciler) Reconcile(ctx context.Context, req ctrl.Request) (ctrl.Result, error) {
    logger := log.FromContext(ctx).WithValues("p", req.NamespacedName)

    var obj examplev1alpha1.Policy
    if err := r.Get(ctx, req.NamespacedName, &obj); err != nil {
        if apierrors.IsNotFound(err) {
            return ctrl.Result{}, nil
        }
        return ctrl.Result{}, fmt.Errorf("fetch p: %w", err)
    }

    if !obj.DeletionTimestamp.IsZero() {
        return r.handleDelete(ctx, &obj)
    }

    if !controllerutil.ContainsFinalizer(&obj, pFinalizer) {
        controllerutil.AddFinalizer(&obj, pFinalizer)
        if err := r.Update(ctx, &obj); err != nil {
            return ctrl.Result{}, fmt.Errorf("add finalizer: %w", err)
        }
        return ctrl.Result{Requeue: true}, nil
    }

    logger.Info("reconciling", "spec", obj.Spec)

    // TODO: implement domain-specific reconciliation.
    // 1. Compute desired state from obj.Spec
    // 2. Compare to actual state in cluster
    // 3. Apply diffs (create / update child resources with OwnerReference)
    // 4. Update status

    obj.Status.Phase = "Running"
    obj.Status.ObservedGeneration = obj.Generation
    meta.SetStatusCondition(&obj.Status.Conditions, metav1.Condition{
        Type:               "Available",
        Status:             metav1.ConditionTrue,
        Reason:             "Reconciled",
        Message:            "Operator reconciled successfully",
        ObservedGeneration: obj.Generation,
        LastTransitionTime: metav1.Now(),
    })
    if err := r.Status().Update(ctx, &obj); err != nil {
        return ctrl.Result{}, fmt.Errorf("update status: %w", err)
    }

    return ctrl.Result{RequeueAfter: 5 * time.Minute}, nil
}

func (r *PolicyReconciler) handleDelete(ctx context.Context, obj *examplev1alpha1.Policy) (ctrl.Result, error) {
    logger := log.FromContext(ctx)
    if !controllerutil.ContainsFinalizer(obj, pFinalizer) {
        return ctrl.Result{}, nil
    }
    logger.Info("cleanup before delete")

    // TODO: cleanup external resources here.
    // If cleanup fails, return RequeueAfter (don't remove finalizer).
    // Always have a max-age on cleanup attempts to prevent stuck finalizers.

    controllerutil.RemoveFinalizer(obj, pFinalizer)
    if err := r.Update(ctx, obj); err != nil {
        return ctrl.Result{}, fmt.Errorf("remove finalizer: %w", err)
    }
    return ctrl.Result{}, nil
}

func (r *PolicyReconciler) SetupWithManager(mgr ctrl.Manager) error {
    return ctrl.NewControllerManagedBy(mgr).
        For(&examplev1alpha1.Policy{}, builder.WithPredicates(predicate.GenerationChangedPredicate{})).
        Complete(r)
}
