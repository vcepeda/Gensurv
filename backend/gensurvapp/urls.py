# gensurvapp/urls_api.py
from django.urls import path
from . import views, views_amplicon, views_norotracer

app_name = "gensurvapp_api"

urlpatterns = [
    # uploads (already exist)
    path("api/upload/single/", views.SingleUploadAPIView.as_view(), name="single-upload"),
    path("api/upload/bulk/", views.BulkUploadAPIView.as_view(), name="bulk-upload"),
    path("api/upload/cogdat/", views.CogdatUploadAPIView.as_view(), name="cogdat-upload"),

    # dashboard
    path("api/dashboard/", views.DashboardAPIView.as_view(), name="dashboard"),
    path("api/analysis-status/toggle/", views.AdminToggleAnalysisStatusAPIView.as_view(), name="admin-toggle-analysis-status"),

    # deletion
    path("api/submissions/<int:submission_id>/request-deletion/", views.RequestSubmissionDeletionAPIView.as_view(), name="request-submission-deletion"),

    # resubmission
    path("api/submissions/<int:submission_id>/resubmissions/<str:file_type>/", views.ResubmitFileAPIView.as_view(), name="resubmit-file"),
    path("api/submissions/<int:submission_id>/resubmissions/<str:file_type>/history/", views.ResubmissionHistoryAPIView.as_view(), name="resubmission-history"),

    # submission
    path("api/submissions/<int:submission_id>/samples/", views.SubmissionSamplesAPIView.as_view(), name="submission_samples_api"),
    path(
        "api/submissions/<int:submission_id>/results/dashboard/",
        views.SubmissionResultsDashboardAPIView.as_view(),
        name="submission_results_dashboard_api",
    ),
    path(
        "api/submissions/<int:submission_id>/results/resistance-heatmap/",
        views.SubmissionResistanceHeatmapAPIView.as_view(),
        name="submission_resistance_heatmap_api",
    ),
    path(
        "api/submissions/<int:submission_id>/results/clustering/",
        views.SubmissionClusteringAPIView.as_view(),
        name="submission_clustering_api",
    ),
    path(
        "api/epidemiology/clusters/",
        views.EpidemiologyClustersAPIView.as_view(),
        name="epidemiology_clusters_api",
    ),
    path(
        "api/epidemiology/ring-trial-concordance/",
        views.EpidemiologyRingTrialConcordanceAPIView.as_view(),
        name="epidemiology_ring_trial_concordance_api",
    ),
    path(
        "api/epidemiology/resistance-mechanism/",
        views.EpidemiologyResistanceMechanismAPIView.as_view(),
        name="epidemiology_resistance_mechanism_api",
    ),
    path(
        "api/epidemiology/plasmid-spread/",
        views.EpidemiologyPlasmidSpreadAPIView.as_view(),
        name="epidemiology_plasmid_spread_api",
    ),
    path(
        "api/epidemiology/virulence-convergence/",
        views.EpidemiologyVirulenceConvergenceAPIView.as_view(),
        name="epidemiology_virulence_convergence_api",
    ),
    path(
        "api/epidemiology/resistance-trend/",
        views.EpidemiologyResistanceTrendAPIView.as_view(),
        name="epidemiology_resistance_trend_api",
    ),
    path(
        "api/epidemiology/geographic-spread/",
        views.EpidemiologyGeographicSpreadAPIView.as_view(),
        name="epidemiology_geographic_spread_api",
    ),
    path(
        "api/submissions/<int:submission_id>/samples/<str:sample_id>/result-files/",
        views.SubmissionSampleResultFilesAPIView.as_view(),
        name="submission_sample_result_files_api",
    ),
    path(
        "api/submissions/<int:submission_id>/samples/<str:sample_id>/analyses/",
        views.SubmissionSampleAnalysesAPIView.as_view(),
        name="submission_sample_analyses_api",
    ),
    path(
        "api/submissions/<int:submission_id>/samples/<str:sample_id>/result-file/",
        views.SubmissionSampleResultFileContentAPIView.as_view(),
        name="submission_sample_result_file_api",
    ),
    path("api/submissions/<int:submission_id>/statistics/", views.SubmissionStatisticsAPIView.as_view(), name="submission_statistics_api"),

    # amplicon-nf (norovirus)
    path(
        "api/submissions/<int:submission_id>/amplicon-results/",
        views_amplicon.AmpliconResultsAPIView.as_view(),
        name="amplicon_results_api",
    ),
    path(
        "api/submissions/<int:submission_id>/amplicon-results/file/",
        views_amplicon.AmpliconResultFileAPIView.as_view(),
        name="amplicon_result_file_api",
    ),

    # NoroTracer (norovirus)
    path(
        "api/submissions/<int:submission_id>/norotracer-results/",
        views_norotracer.NoroTracerResultsAPIView.as_view(),
        name="norotracer_results_api",
    ),
    path(
        "api/submissions/<int:submission_id>/norotracer-results/file/",
        views_norotracer.NoroTracerResultFileAPIView.as_view(),
        name="norotracer_result_file_api",
    ),
    path("api/statistics/global/", views.GlobalStatisticsAPIView.as_view(), name="global_statistics_api"),

]
