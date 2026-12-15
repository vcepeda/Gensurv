import { createRouter, createWebHistory } from "vue-router";
import { useAuthStore } from "./stores/auth";
import LoginView from "@/views/LoginView.vue";
import LogoutView from "@/views/LogoutView.vue";
import RegisterView from "./views/RegisterView.vue";
import PasswordResetView from "./views/PasswordReset.vue";
import HomeView from "./views/HomeView.vue";
import HelpGensurvView from "./views/HelpGensurvView.vue";
import HelpNumSarView from "./views/HelpNumSarView.vue";
import HelpCogdatView from "./views/HelpCogdatView.vue";
import FooterLinksView from "./views/FooterLinksView.vue";
import AboutView from "./views/AboutView.vue";
import ResearchView from "./views/ResearchView.vue";
import UploadGensurvView from "./views/UploadGensurvView.vue";
import UploadNumSarView from "./views/UploadNumSarView.vue";
import UploadCogdatView from "./views/UploadCogdatView.vue";
import DashboardView from "./views/DashboardView.vue"
import ResultsView from "./views/ResultsView.vue";
import ResubmitView from "./views/ResubmitView.vue";
import SubmissionResultsView from "./views/SubmissionResultView.vue"
import SubmissionResultsDashboardView from "./views/SubmissionResultsDashboardView.vue"
import SubmissionSampleResultFilesView from "./views/SubmissionSampleResultFilesView.vue"
import SubmissionSampleResultFileView from "./views/SubmissionSampleResultFileView.vue"
import SampleReportView from "./views/SampleReportView.vue"
import MetadataFileView from "./views/MetadataFileView.vue"
import MetadataStatisticsView from "./views/MetadataStatisticsView.vue"
import GlobalStatisticsView from "./views/GlobalStatisticsView.vue"
import EpidemiologyView from "./views/EpidemiologyView.vue"

const routes = [
  { path: "/", component: HomeView },
  { path: "/login", name: "login", component: LoginView },
  { path: "/logout", component: LogoutView },
  { path: "/register", component: RegisterView },
  { path: "/password-reset", name: "password_reset", component: PasswordResetView },
  {
    path: "/password-reset/:uid/:token",
    name: "password_reset_confirm",
    component: PasswordResetView,
    props: true,
  },
  { path: "/help", component: HelpGensurvView },
  { path: "/help/gensurv", component: HelpGensurvView },
  { path: "/help/num-sar", component: HelpNumSarView },
  { path: "/help/cogdat", component: HelpCogdatView },
  { path: "/impressum", component: FooterLinksView, meta: {pageKey: "impressum" }},
  { path: "/contact", component: FooterLinksView, meta: {pageKey: "contact" }},
  { path: "/privacy", component: FooterLinksView, meta: {pageKey: "privacy" }},
  { path: "/accessibility", component: FooterLinksView, meta: {pageKey: "accessibility" }},
  { path: "/about", component: AboutView },
  { path: "/research", component: ResearchView },
  { path: "/upload", redirect: "/upload/gensurv" },
  { path: "/upload/gensurv", component: UploadGensurvView },
  { path: "/upload/num-sar", component: UploadNumSarView },
  { path: "/upload/cogdat", component: UploadCogdatView },
  { path: "/dashboard", component: DashboardView },
  { path: "/results", name: "results_overview", component: ResultsView },
  {
    path: "/statistics",
    name: "global_statistics",
    component: GlobalStatisticsView,
  },
  {
    path: "/epidemiology",
    name: "epidemiology",
    component: EpidemiologyView,
    meta: { requiresAuth: true },
  },
  {
      path: "/submissions/:submissionId/results",
      name: "submission_results",
      component: SubmissionResultsView,
    },
  {
      path: "/submissions/:submissionId/results/dashboard",
      name: "submission_results_dashboard",
      component: SubmissionResultsDashboardView,
    },
  {
      path: "/submissions/:submissionId/results/:sampleId/report",
      name: "submission_sample_report",
      component: SampleReportView,
    },
  {
      path: "/submissions/:submissionId/results/:sampleId/files",
      name: "submission_sample_result_files",
      component: SubmissionSampleResultFilesView,
    },
  {
      path: "/submissions/:submissionId/results/:sampleId/files/view",
      name: "submission_sample_result_file_view",
      component: SubmissionSampleResultFileView,
      meta: { fullscreen: true },
    },
  {
    path: "/metadata-file-view",
    name: "metadata_file_view",
    component: MetadataFileView,
    meta: { requiresAuth: true },
  },
  {
    path: "/submissions/:submissionId/statistics",
    name: "metadata_statistics",
    component: MetadataStatisticsView,
    meta: { requiresAuth: true }
  },
  { 
    path: "/resubmit/:submissionId/:fileType", 
    name: "resubmit",
    component: ResubmitView,
    meta: { requiresAuth: true }
  },

];

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior() {
    // Always scroll to top on route change
    return { top: 0, left: 0 }
  },
});

router.beforeEach(async (to) => {
  const auth = useAuthStore();

  if (!to.meta.requiresAuth) return true;

  if (auth.isAuthenticated) return true;

  await auth.fetchUser();

  if (!auth.isAuthenticated) {
    return { name: "login", query: { next: to.fullPath } };
  }

  return true;
});

export default router;
