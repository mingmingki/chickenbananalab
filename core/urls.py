from . import quantity_views
from . import bim_views
from . import gemini_usage_views
from . import admin_home_views
from . import post_health
from . import business_center_views, business_company_views, business_data_views, business_editorial_views
from . import business_flow_views
from . import calc_views
from . import post_share
from . import worksite_views
from . import cut_app_views, cut_views
from . import drawing_views
from . import trade_revenue_views
from . import ai_post_page
from . import content_list
from . import naver_views
from . import shorts_editor_views
from . import video_views
from .ip_tools import ip_lookup_api
from django.urls import path
from . import views
from . import program_downloads
from . import home_program_downloads
from . import account_extras
from .crypto_market import crypto_market_api


from .job_views import (
    job_main,
    job_start,
    api_get_questions,
    api_transcribe_answer,
    api_analyze_interview,
    api_download_report,
)

from django.urls import path as cbl_path
from . import views as cbl_views
from . import views as cbl_views_v21_2

from . import business_hq_views, business_app_intel_views, business_app_growth_views
from . import business_ops_views, business_growth_views, business_digital_views, business_market_views, business_pilot_views, business_store_views

urlpatterns = [
    path("api/business-center/trade-snapshot/", trade_revenue_views.trade_snapshot_ingress, name="trade_snapshot_ingress"),
    path("dashboard/business-center/", business_center_views.business_center, name="business_center"),
    path("dashboard/business-center/hq/", business_hq_views.home, name="business_hq_home"),
    path("dashboard/business-center/hq/pipeline/", business_hq_views.pipeline_board, name="business_hq_pipeline"),
    path("dashboard/business-center/hq/pipeline/action/", business_hq_views.pipeline_action, name="business_hq_pipeline_action"),
    path("dashboard/business-center/hq/growth-intel/", business_app_growth_views.board, name="business_hq_growth_intel"),
    path("dashboard/business-center/hq/growth-intel/action/", business_app_growth_views.action, name="business_hq_growth_intel_action"),
    path("dashboard/business-center/hq/apps/", business_app_intel_views.board, name="business_hq_apps"),
    path("dashboard/business-center/hq/apps/action/", business_app_intel_views.action, name="business_hq_apps_action"),
    path("dashboard/business-center/hq/apps/tickets/<int:pk>/", business_app_intel_views.export, name="business_hq_app_export"),
    path("dashboard/business-center/hq/research/", business_hq_views.research_board, name="business_hq_research"),
    path("dashboard/business-center/hq/research/scan/", business_hq_views.research_scan, name="business_hq_research_scan"),
    path("dashboard/business-center/hq/opportunity/new/", business_hq_views.opportunity_create, name="business_hq_opportunity_create"),
    path("dashboard/business-center/hq/opportunity/<int:pk>/", business_hq_views.opportunity_page, name="business_hq_opportunity"),
    path("dashboard/business-center/hq/opportunity/<int:pk>/action/", business_hq_views.opportunity_action, name="business_hq_opportunity_action"),
    path("dashboard/business-center/hq/products/", business_hq_views.products, name="business_hq_products"),
    path("dashboard/business-center/hq/plan/<int:pk>/", business_hq_views.plan_page, name="business_hq_plan"),
    path("dashboard/business-center/hq/plan/<int:pk>/action/", business_hq_views.plan_action, name="business_hq_plan_action"),
    path("dashboard/business-center/hq/marketing/", business_hq_views.marketing_board, name="business_hq_marketing"),
    path("dashboard/business-center/hq/campaign/<int:pk>/", business_hq_views.campaign_action, name="business_hq_campaign_action"),
    path("dashboard/business-center/hq/revenue/", business_hq_views.revenue_board, name="business_hq_revenue"),
    path("dashboard/business-center/hq/revenue/action/", business_hq_views.revenue_action, name="business_hq_revenue_action"),
    path("dashboard/business-center/hq/savings/", business_hq_views.savings_board, name="business_hq_savings"),
    path("dashboard/business-center/hq/savings/action/", business_hq_views.savings_action, name="business_hq_savings_action"),
    path("dashboard/business-center/hq/ops/", business_hq_views.ops_board, name="business_hq_ops"),
    path("dashboard/business-center/hq/ops/action/", business_hq_views.ops_action, name="business_hq_ops_action"),
    path("go/m/<slug:code>/", business_hq_views.campaign_go, name="business_campaign_go"),
    path("dashboard/business-center/market/", business_market_views.board, name="business_market"),
    path("dashboard/business-center/market/propose/", business_market_views.propose_market, name="business_market_propose"),
    path("dashboard/business-center/market/refresh/", business_market_views.refresh, name="business_market_refresh"),
    path("dashboard/business-center/pilot/", business_pilot_views.board, name="business_pilot"),
    path("dashboard/business-center/pilot/create/<int:pk>/", business_pilot_views.create, name="business_pilot_create"),
    path("dashboard/business-center/pilot/<int:pk>/preview/", business_pilot_views.preview, name="business_pilot_preview"),
    path("dashboard/business-center/pilot/<int:pk>/", business_pilot_views.action, name="business_pilot_action"),
    path("go/pilot/<uuid:token>/", business_pilot_views.survey, name="business_pilot_survey"),
    path("go/pilot/<uuid:token>/submit/", business_pilot_views.submit, name="business_pilot_submit"),
    path("dashboard/business-center/test-store/", business_store_views.board, name="business_test_store"),
    path("dashboard/business-center/test-store/prepare/<int:pk>/", business_store_views.prepare, name="business_test_listing_prepare"),
    path("dashboard/business-center/test-store/listing/<int:pk>/", business_store_views.listing_action, name="business_test_listing_action"),
    path("dashboard/business-center/test-store/order/create/<int:pk>/", business_store_views.order_create, name="business_test_order_create"),
    path("dashboard/business-center/test-store/order/<uuid:token>/", business_store_views.order_page, name="business_test_order"),
    path("dashboard/business-center/test-store/order/<uuid:token>/return/", business_store_views.payment_return, name="business_test_return"),
    path("dashboard/business-center/test-store/order/<uuid:token>/failure/", business_store_views.failure, name="business_test_failure"),
    path("dashboard/business-center/test-store/order/<uuid:token>/action/", business_store_views.order_action, name="business_test_order_action"),
    path("dashboard/business-center/test-store/order/<uuid:token>/download/", business_store_views.file_download, name="business_test_download"),
    path("dashboard/business-center/digital/", business_digital_views.studio, name="business_digital"),
    path("dashboard/business-center/digital/create/", business_digital_views.create, name="business_digital_create"),
    path("dashboard/business-center/digital/<int:pk>/", business_digital_views.action, name="business_digital_action"),
    path("dashboard/business-center/digital/<int:pk>/download/", business_digital_views.download, name="business_digital_download"),
    path("dashboard/business-center/growth/", business_growth_views.board, name="business_growth"),
    path("dashboard/business-center/growth/create/", business_growth_views.create, name="business_growth_create"),
    path("dashboard/business-center/growth/candidate/<int:pk>/", business_growth_views.candidate, name="business_growth_candidate"),
    path("dashboard/business-center/growth/<int:pk>/", business_growth_views.action, name="business_growth_action"),
    path("dashboard/business-center/control/", business_ops_views.control, name="business_ops_control"),
    path("dashboard/business-center/assets/", business_ops_views.assets, name="business_assets"),
    path("dashboard/business-center/assets/upload/", business_ops_views.asset_upload, name="business_asset_upload"),
    path("dashboard/business-center/assets/<int:pk>/image/", business_ops_views.asset_image, name="business_asset_image"),
    path("dashboard/business-center/jobs/<int:pk>/", business_center_views.business_job_action, name="business_job_action"),
    path("dashboard/business-center/finance/", business_company_views.finance_record, name="business_finance_record"),
    path("dashboard/business-center/work/<int:pk>/", business_company_views.work_action, name="business_work_action"),
    path("go/growth/<uuid:token>/", business_growth_views.go, name="business_growth_go"),
    path("go/share/<int:post_id>/<str:channel>/", post_share.share_click, name="post_share_click"),
    path("go/<slug:code>/", business_flow_views.go, name="business_go"),
    path("api/business-center/app-status/", business_flow_views.status_ingress, name="business_status_ingress"),
    path("dashboard/business-center/flow/", business_flow_views.board, name="business_flow"),
    path("dashboard/business-center/flow/add/", business_flow_views.project_add, name="business_project_add"),
    path("dashboard/business-center/flow/stages/", business_flow_views.stage_all, name="business_stage_all"),
    path("dashboard/business-center/flow/policy/", business_flow_views.policy_save, name="business_policy"),
    path("dashboard/business-center/flow/status/", business_flow_views.status_upload, name="business_status_upload"),
    path("dashboard/business-center/flow/app/<int:pk>/", business_flow_views.project_page, name="business_project"),
    path("dashboard/business-center/flow/app/<int:pk>/save/", business_flow_views.project_save, name="business_project_save"),
    path("dashboard/business-center/flow/app/<int:pk>/action/", business_flow_views.project_action, name="business_project_action"),
    path("dashboard/business-center/promotions/", business_flow_views.promotions, name="business_promotions"),
    path("dashboard/business-center/tools/", calc_views.tools_page, name="business_tools"),
    path("dashboard/business-center/tools/lead/<int:pk>/", calc_views.lead_action, name="business_lead_action"),
    path("dashboard/business-center/promotions/<int:pk>/", business_flow_views.promotion_action, name="business_promotion_action"),
    path("dashboard/business-center/finance/<int:pk>/", business_company_views.finance_edit, name="business_finance_edit"),
    path("dashboard/business-center/connections/", business_data_views.connections, name="business_connections"),
    path("dashboard/business-center/editorial/", business_editorial_views.editorial, name="business_editorial"),
    path("dashboard/business-center/editorial/submit/", business_editorial_views.editorial_submit, name="business_editorial_submit"),
    path("dashboard/business-center/connections/apple/configure/", business_data_views.apple_configure, name="business_apple_configure"),
    path("dashboard/business-center/connections/google/configure/", business_data_views.configure, name="business_google_configure"),
    path("dashboard/business-center/connections/google/callback/", business_data_views.google_callback, name="business_google_callback"),
    path("dashboard/business-center/connections/google/<str:provider>/start/", business_data_views.google_start, name="business_google_start"),
    path("dashboard/business-center/connections/<str:provider>/action/", business_data_views.connection_action, name="business_connection_action"),
    path("dashboard/business-center/connections/csv/template/", business_data_views.csv_template, name="business_csv_template"),
    path("dashboard/business-center/connections/csv/import/", business_data_views.csv_import, name="business_csv_import"),
    path("api/cblcad/v29/open-session/", views.cblcad_oda_removed_api, name="cblcad_v29_open_session"),
    path("api/cblcad/free-dwg-to-dxf/", views.cblcad_free_dwg_local_api, name="cblcad_free_dwg_local_api"),
    path("api/cblcad/free-dwg-native-open/", views.cblcad_free_dwg_native_open_api, name="cblcad_free_dwg_native_open_api"),
    path("api/cblcad/free-dwg-native-save-path/", views.cblcad_free_dwg_native_save_path_api, name="cblcad_free_dwg_native_save_path_api"),
    path("api/cblcad/free-dwg-save/", views.cblcad_free_dwg_save_local_api, name="cblcad_free_dwg_save_local_api"),
    path("api/cblcad/free-dwg-download/<str:token>/", views.cblcad_free_dwg_download_api, name="cblcad_free_dwg_download_api"),
    path("api/cblcad/v29/save-ops/", views.cblcad_oda_removed_api, name="cblcad_v29_save_ops"),

cbl_path("api/cblcad/csrf/", cbl_views.cblcad_csrf, name="cblcad_csrf"),
    # CBL CAD DWG BEST DXF URLS V1 START
    # 기존 프론트가 /api/cblcad/dwg-to-dxf/ 를 호출하면 이 새 백엔드가 먼저 잡는다.
    path("api/cblcad/dwg-to-dxf/", views.cblcad_oda_removed_api, name="cblcad_dwg_to_dxf_best_v1"),
    # 직접 테스트용 별도 엔드포인트
    path("api/cblcad/dwg-to-best-dxf/", views.cblcad_oda_removed_api, name="cblcad_dwg_to_best_dxf_v1"),
    # CBL CAD DWG BEST DXF URLS V1 END

    # ABCHICKEND BIM PRO
    path("bim-pro/", bim_views.bim_pro, name="bim_pro"),
    path("api/bim/projects/", bim_views.api_projects, name="bim_api_projects"),
    path("api/bim/projects/<int:pid>/action/", bim_views.api_project_action, name="bim_api_project_action"),
    path("api/bim/projects/<int:pid>/upload/", bim_views.api_upload, name="bim_api_upload"),
    path("api/bim/projects/<int:pid>/prices/", bim_views.api_prices, name="bim_api_prices"),
    path("api/bim/projects/<int:pid>/prices/import/", bim_views.api_prices_import, name="bim_api_prices_import"),
    path("api/bim/prices/template/", bim_views.api_prices_template, name="bim_api_prices_template"),
    path("api/bim/versions/<int:vid>/status/", bim_views.api_version_status, name="bim_api_version_status"),
    path("api/bim/versions/<int:vid>/action/", bim_views.api_version_action, name="bim_api_version_action"),
    path("api/bim/versions/<int:vid>/result/", bim_views.api_result, name="bim_api_result"),
    path("api/bim/versions/<int:vid>/geometry/<str:kind>/", bim_views.api_geometry, name="bim_api_geometry"),
    path("api/bim/versions/<int:vid>/props/<str:key>/", bim_views.api_props, name="bim_api_props"),
    path("api/bim/versions/<int:vid>/takeoff/", bim_views.api_takeoff, name="bim_api_takeoff"),
    path("api/bim/versions/<int:vid>/adjust/", bim_views.api_adjust, name="bim_api_adjust"),
    path("api/bim/versions/<int:vid>/compare/", bim_views.api_compare, name="bim_api_compare"),
    path("api/bim/versions/<int:vid>/excel/", bim_views.api_excel, name="bim_api_excel"),
    path('quantity/', quantity_views.quantity_main, name='quantity_main'),
    path('quantity/start/', quantity_views.quantity_start, name='quantity_start'),
    path('api/quantity/check-zip/', quantity_views.api_check_zip, name='api_check_zip'),
    path('api/quantity/overview-check/', quantity_views.api_quantity_overview_check, name='api_quantity_overview_check'),
    path('api/quantity/general-notes-check/', quantity_views.api_quantity_general_notes_check, name='api_quantity_general_notes_check'),
    path('api/quantity/drawing-coordination-check/', quantity_views.api_quantity_drawing_coordination_check, name='api_quantity_drawing_coordination_check'),
    path('api/quantity/overview-revise/', quantity_views.api_quantity_overview_revise, name='api_quantity_overview_revise'),
    path('api/quantity/basement-plan-check/', quantity_views.api_quantity_basement_plan_check, name='api_quantity_basement_plan_check'),
    path('api/quantity/review-confirm/', quantity_views.api_quantity_review_confirm, name='api_quantity_review_confirm'),
    path('api/quantity/run/', quantity_views.api_run_quantity, name='api_run_quantity'),
    path('api/quantity/jobs/', quantity_views.api_quantity_jobs, name='api_quantity_jobs'),
    path('api/quantity/progress/', quantity_views.api_quantity_progress, name='api_quantity_progress'),
    path('api/quantity/resume/', quantity_views.api_quantity_resume, name='api_quantity_resume'),
    path('api/quantity/cancel/', quantity_views.api_quantity_cancel, name='api_quantity_cancel'),
    path('api/quantity/confirm-review/', quantity_views.api_quantity_confirm_review, name='api_quantity_confirm_review'),
    path('api/quantity/download-excel/', quantity_views.api_download_excel, name='api_download_excel'),
    path('api/quantity/floor-takeoff/', quantity_views.api_quantity_floor_takeoff, name='api_quantity_floor_takeoff'),
    path('api/quantity/floor-arch/', quantity_views.api_quantity_floor_arch, name='api_quantity_floor_arch'),
    path('api/quantity/drawing-profile/', quantity_views.api_quantity_drawing_profile, name='api_quantity_drawing_profile'),
    path('api/quantity/floor-edits/', quantity_views.api_quantity_floor_edits, name='api_quantity_floor_edits'),
    path('api/quantity/floor-solids/<str:floor_job>/', quantity_views.api_quantity_floor_solids, name='api_quantity_floor_solids'),
    path('quantity/review/<str:floor_job>/', quantity_views.quantity_floor_review, name='quantity_floor_review'),
    path('quantity/learning/', quantity_views.quantity_learning, name='quantity_learning'),
    path('api/quantity/learning/forget/', quantity_views.api_quantity_learning_forget, name='api_quantity_learning_forget'),
    path('api/quantity/floor-lines/', quantity_views.api_quantity_floor_lines, name='api_quantity_floor_lines'),
    path('api/quantity/plan-ask/', quantity_views.api_quantity_plan_ask, name='api_quantity_plan_ask'),
    path('api/quantity/floor-rebar/', quantity_views.api_quantity_floor_rebar, name='api_quantity_floor_rebar'),

    path("job/", job_main, name="job_main"),
    path("job/start/", job_start, name="job_start"),
    path("ai-construction-jobs/", job_main, name="ai_construction_jobs"),
    path("api/job/questions/", api_get_questions, name="api_job_questions"),
    path("api/job/transcribe-answer/", api_transcribe_answer, name="api_job_transcribe_answer"),
    path("api/job/analyze/", api_analyze_interview, name="api_job_analyze"),
    path("api/job/download-report/", api_download_report, name="api_job_download_report"),

    path("api/cblcad/dxf-to-dwg/", views.cblcad_oda_removed_api, name="cblcad_dxf_to_dwg_save_api"),
    path("api/cblcad/dxf-to-dwg", views.cblcad_oda_removed_api, name="cblcad_dxf_to_dwg_save_api_no_slash"),

    path("api/cblcad/dwg-to-dxf/", views.cblcad_oda_removed_api, name="cblcad_dwg_to_dxf_clean_api"),
    path("api/cblcad/dwg-to-dxf", views.cblcad_oda_removed_api, name="cblcad_dwg_to_dxf_best_v21_5_no_slash"),



    path('calendar-delete/<int:pk>/', views.calendar_event_delete_now_view, name='calendar_event_delete_now_view'),
    # CBL_CALENDAR_REAL_ACTION_URL_START
    path('api/calendar-events/<int:pk>/delete-real/', views.calendar_event_delete_real_api, name='calendar_event_delete_real_api'),
    path('api/calendar-events/<int:pk>/update-real/', views.calendar_event_update_real_api, name='calendar_event_update_real_api'),
    # CBL_CALENDAR_REAL_ACTION_URL_END

    # CBL_CALENDAR_FORCE_DELETE_URL_START
    path('api/calendar-events/<int:pk>/force-delete/', views.calendar_event_force_delete_api, name='calendar_event_force_delete_api'),
    # CBL_CALENDAR_FORCE_DELETE_URL_END

    path('api/calendar-events/create/', views.calendar_event_create_api, name='calendar_event_create_api'),
    # CBL_CALENDAR_AI_SUGGEST_URL_START
    path('api/calendar-events/ai-suggest/', views.calendar_ai_suggest_api, name='calendar_ai_suggest_api'),
    path('api/calendar-events/ai-bulk-create/', views.calendar_ai_bulk_create_api, name='calendar_ai_bulk_create_api'),
    # CBL_CALENDAR_AI_SUGGEST_URL_END
    # CBL_CALENDAR_FINAL_DELETE_URL_START
    path('api/calendar-events/<int:pk>/delete-final/', views.calendar_event_delete_final_api, name='calendar_event_delete_final_api'),
    path('api/calendar-events/<int:pk>/update-final/', views.calendar_event_update_final_api, name='calendar_event_update_final_api'),
    # CBL_CALENDAR_FINAL_DELETE_URL_END

    # CBL_CALENDAR_CLEAN_DELETE_URL_START
    path('api/calendar-events/<int:pk>/update-clean/', views.calendar_event_update_clean_api, name='calendar_event_update_clean_api'),
    path('api/calendar-events/<int:pk>/delete-clean/', views.calendar_event_delete_clean_api, name='calendar_event_delete_clean_api'),
    # CBL_CALENDAR_CLEAN_DELETE_URL_END


    # CBL_CALENDAR_EDIT_DELETE_URL_V3_START
    path('api/calendar-events/<int:pk>/update-v3/', views.calendar_event_update_v3_api, name='calendar_event_update_v3_api'),
    path('api/calendar-events/<int:pk>/delete-v3/', views.calendar_event_delete_v3_api, name='calendar_event_delete_v3_api'),
    # CBL_CALENDAR_EDIT_DELETE_URL_V3_END


    # CBL_CALENDAR_EDIT_DELETE_URL_V2_START
    path('api/calendar-events/<int:pk>/update/', views.calendar_event_update_api, name='calendar_event_update_api'),
    path('api/calendar-events/<int:pk>/delete/', views.calendar_event_delete_api, name='calendar_event_delete_api'),
    # CBL_CALENDAR_EDIT_DELETE_URL_V2_END


    # CBL_CALENDAR_MANAGE_URLS_START
    # CBL_CALENDAR_MANAGE_URLS_END



    path('api/calendar-events/', views.calendar_events_month_api, name='calendar_events_month_api'),

    path(
        "api/program-downloads/status/",
        program_downloads.program_download_status,
        name="program_download_status",
    ),
    path(
        "api/program-downloads/<slug:slug>/<str:platform>/upload/",
        program_downloads.program_download_upload,
        name="program_download_upload",
    ),
    path(
        "api/program-downloads/<slug:slug>/<str:platform>/delete/",
        program_downloads.program_download_delete,
        name="program_download_delete",
    ),
    path(
        "api/program-downloads/<slug:slug>/<str:platform>/publish/",
        program_downloads.program_download_publish,
        name="program_download_publish",
    ),
    path(
        "api/program-downloads/<slug:slug>/<str:platform>/get/",
        program_downloads.program_download_file,
        name="program_download_file",
    ),

    path("api/home-programs/status/", home_program_downloads.home_program_status, name="home_program_status"),
    path("api/home-programs/upload/", home_program_downloads.home_program_upload, name="home_program_upload"),
    path("api/home-programs/<int:pk>/toggle/", home_program_downloads.home_program_toggle_public, name="home_program_toggle_public"),
    path("api/home-programs/<int:pk>/delete/", home_program_downloads.home_program_delete, name="home_program_delete"),
    path("api/home-programs/<int:pk>/get/", home_program_downloads.home_program_file, name="home_program_file"),

    path("api/signup/username-available/", account_extras.api_username_available, name="signup_username_available"),

    path("api/crypto-market/", crypto_market_api, name="crypto_market_api"),
    path("chickenbanana-cut/generate/", views.chickenbanana_cut_generate, name="chickenbanana_cut_generate"),
    path("chickenbanana-cut/ai-script/", views.chickenbanana_cut_ai_script, name="chickenbanana_cut_ai_script"),
    path("mini-capcut/", views.mini_capcut_home, name="mini_capcut_home"),
    path("mini-capcut/post/<int:post_id>/", views.mini_capcut_editor, name="mini_capcut_editor"),
    path("mini-capcut/upload/", views.mini_capcut_upload, name="mini_capcut_upload"),
    path("mini-capcut/save/", views.mini_capcut_save, name="mini_capcut_save"),
    path("mini-capcut/export/", views.mini_capcut_export, name="mini_capcut_export"),
    # AB치킨D컷 편집기 — AI 쇼츠 화면(자동으로 만든 쇼츠 고치기 → 다시 만들기 → 영상 글로 올리기)
    path("mini-capcut/shorts/upload/", shorts_editor_views.shorts_editor_upload, name="shorts_editor_upload"),
    path("mini-capcut/post/<int:post_id>/shorts/save/", shorts_editor_views.shorts_editor_save, name="shorts_editor_save"),
    path("mini-capcut/post/<int:post_id>/shorts/status/", shorts_editor_views.shorts_editor_status, name="shorts_editor_status"),
    path("mini-capcut/post/<int:post_id>/shorts/publish/", shorts_editor_views.shorts_editor_publish, name="shorts_editor_publish"),

    path("tools/ip-lookup/", ip_lookup_api, name="ip_lookup_api"),
    path("", views.home, name="home"),
    path("experience-vault/", views.experience_vault, name="experience_vault"),
    path("search/", content_list.search, name="search"),
    path("latest/", content_list.content_list, name="content_list"),

    path("architecture/", views.category_page, {"slug": "architecture"}, name="architecture"),
    path("construction-work/", views.category_page, {"slug": "construction_work"}, name="construction_work"),
    path("construction-tech/", views.category_page, {"slug": "construction_tech"}, name="construction_tech"),
    path("construction-realestate/", views.category_page, {"slug": "construction_real"}, name="construction_real"),
    path("realestate/", views.category_page, {"slug": "realestate"}, name="realestate"),
    path("bim/", views.category_page, {"slug": "bim"}, name="bim"),
    path("finance/", views.category_page, {"slug": "finance"}, name="finance"),
    path("tech/", views.category_page, {"slug": "tech"}, name="tech"),
    path("program/", views.category_page, {"slug": "program"}, name="program"),
    path("program/download/", program_downloads.program_download_page, name="program_download_page"),
    # ABCHICKEND CUT 웹판(영상 편집기). 영상 파일은 받지 않고 편집 내용만 저장한다.
    path("cut/", cut_views.cut_intro, name="cut_intro"),
    path("cut/studio/", cut_views.cut_studio, name="cut_studio"),
    path("cut/app/", cut_app_views.cut_app_login, name="cut_app_login"),
    path("cut/app/enter/", cut_app_views.cut_app_enter, name="cut_app_enter"),
    path("cut/voice/", cut_views.cut_voice, name="cut_voice"),
    path("cut/music/", cut_views.cut_music, name="cut_music"),
    path("cut/photos/", cut_views.cut_photos, name="cut_photos"),
    path("cut/app.webmanifest", cut_views.cut_manifest, name="cut_manifest"),
    path("cut/api/films/", cut_views.cut_films, name="cut_films"),
    path("cut/api/films/<str:key>/", cut_views.cut_film, name="cut_film"),
    path("drawing/", drawing_views.drawing_intro, name="drawing_intro"),
    path("drawing/app/", drawing_views.drawing_app, name="drawing_app"),
    path("dynamo-automation/", views.category_page, {"slug": "dynamo_automation"}, name="dynamo_automation"),
    path("four-d-five-d/", views.category_page, {"slug": "four_d_five_d"}, name="four_d_five_d"),
    path("tool-recommend/", views.category_page, {"slug": "tool_recommend"}, name="tool_recommend"),
    path("life/", views.category_page, {"slug": "life"}, name="life"),

    path("post/add/", views.post_create, name="post_create"),
    path("video/upload/", video_views.video_post_upload, name="video_post_upload"),

    # 기존 숫자 주소 유지
    path("post/<int:pk>/", views.post_detail_redirect, name="post_detail"),

    # SEO용 한글 slug 주소
    path("post/slug/<path:slug>/", views.post_detail_by_slug, name="post_detail_slug"),

    path(
        "post/<int:pk>/comments/add/",
        views.comment_create,
        name="comment_create",
    ),
    path(
        "comments/<int:comment_id>/delete/",
        views.comment_delete,
        name="comment_delete",
    ),

    path("post/<int:pk>/edit/", views.post_update, name="post_update"),
    path("post/<int:pk>/delete/", views.post_delete, name="post_delete"),
    path("post/<int:pk>/publish/", views.post_publish, name="post_publish"),
    path("post/<int:pk>/owner-check/", views.post_owner_check, name="post_owner_check"),
    path("post/<int:pk>/unpublish/", views.post_unpublish, name="post_unpublish"),
    path("post/<int:pk>/naver-thumbnail/", naver_views.post_naver_thumbnail, name="post_naver_thumbnail"),
    path("post/<int:pk>/translate-en/", views.post_translate_english, name="post_translate_english"),
    path("about/", views.about, name="about"),
    path("contact/", calc_views.contact, name="contact"),
    path("tools/", worksite_views.worksite_tools, name="worksite_tools"),
    path("tools/forms/", worksite_views.form_index, name="worksite_forms"),
    path("tools/forms/<slug:slug>/", worksite_views.form_page, name="worksite_form"),
    path("tools/forms/<slug:slug>/preview.jpg", worksite_views.form_preview, name="worksite_form_preview"),
    path("tools/forms/<slug:slug>/<str:fmt>/", worksite_views.form_download, name="worksite_form_download"),
    path("calc/", calc_views.calc_hub, name="calc_hub"),
    path("calc/<slug:slug>/", calc_views.calc_tool, name="calc_tool"),
    path("calc/<slug:slug>/to/<str:target>/", calc_views.calc_go, name="calc_go"),
    path("go/tool/<str:key>/", calc_views.post_tool_go, name="post_tool_go"),
    path("api/calc/event/", calc_views.calc_event, name="calc_event"),

    path("dashboard/", views.admin_dashboard, name="admin_dashboard"),
    path("dashboard/home/", admin_home_views.admin_home, name="admin_home"),
    path("dashboard/post-check/", post_health.post_health_page, name="post_health"),
    path("dashboard/posts/bulk/", views.post_bulk_action, name="post_bulk_action"),
    path("dashboard/stats/", views.site_stats, name="site_stats"),
    path("dashboard/gemini-usage/", gemini_usage_views.gemini_usage_dashboard, name="gemini_usage_dashboard"),
    # CBL_AI_FALLBACK_TOPIC_POOL_V1_URL
    path("dashboard/ai-post/", ai_post_page.ai_post_page, name="ai_post_page"),
    path("dashboard/ai-post/status/", ai_post_page.ai_post_status, name="ai_post_status"),

    path("ai-keywords/recommend/", views.ai_keyword_recommend, name="ai_keyword_recommend"),

    path("signup/", views.signup, name="signup"),
    path("profile/setup/", views.profile_setup, name="profile_setup"),
    path("profile/update/", views.profile_update, name="profile_update"),

    path("dashboard/members/", views.member_manage, name="member_manage"),
    path("dashboard/members/<int:user_id>/role/", views.member_role_update, name="member_role_update"),
    path("dashboard/members/<int:user_id>/delete/", views.member_delete, name="member_delete"),

    path("upload/editor-image/", views.editor_image_upload, name="editor_image_upload"),

    path("terms/", views.terms, name="terms"),
    path("privacy/", views.privacy, name="privacy"),
    path("privacy/calculator/", views.calculator_privacy, name="calculator_privacy"),
    path("privacy/camera/", views.camera_privacy, name="camera_privacy"),
    path("privacy/cleaner/", views.cleaner_privacy, name="cleaner_privacy"),
    path("privacy/compressor/", views.compressor_privacy, name="compressor_privacy"),
    path("privacy/notes/", views.notes_privacy, name="notes_privacy"),
    path("privacy/hangul/", views.hangul_privacy, name="hangul_privacy"),
    path("privacy/subway/", views.subway_privacy, name="subway_privacy"),
    path("privacy/pdf/", views.pdf_privacy, name="pdf_privacy"),
    path("privacy/discovery/", views.discovery_privacy, name="discovery_privacy"),
    path("privacy/english/", views.english_privacy, name="english_privacy"),
    path("privacy/passport/", views.passport_privacy, name="passport_privacy"),
    path("privacy/<slug:slug>/", views.utility_app_privacy, name="utility_app_privacy"),
    path("dashboard/ai-auto-writer/", views.ai_auto_writer_manage, name="ai_auto_writer_manage"),
    path("post/<int:post_id>/generate-shorts/", views.post_generate_shorts, name="post_generate_shorts"),
]
urlpatterns += [
    path("community/", views.community, name="community"),
]


# CBL_VIDEO_LIBRARY_URL_V1
urlpatterns += [
    # 영상(쇼츠·가로 영상)은 글과 따로 둔다 — core/video_views.py
    path("shorts/", video_views.shorts_feed, name="shorts_feed"),
    path("shorts/<int:pk>/", video_views.shorts_watch, name="shorts_watch"),
    path("videos/", video_views.video_home, name="video_home"),
    path("videos/<int:pk>/", video_views.video_watch, name="video_watch"),
    path("videos/<int:pk>/download/", video_views.video_download, name="video_download"),
    path("dashboard/videos/", video_views.video_studio, name="video_studio"),
    path("dashboard/videos/make/", video_views.studio_make, name="video_studio_make"),
    path("dashboard/videos/status/", video_views.studio_status, name="video_studio_status"),
    path("api/videos/", video_views.video_library_api, name="video_library_api"),
    path("api/videos/<int:pk>/view/", video_views.video_view_beacon, name="video_view_beacon"),
    path("api/videos/<int:pk>/save/", video_views.video_save_api, name="video_save_api"),
    path("api/videos/<int:pk>/share/", video_views.video_share_api, name="video_share_api"),
    path("api/videos/<int:pk>/delete/", video_views.video_library_delete_api, name="video_library_delete_api"),
    path("api/videos/<int:pk>/edit-data/", video_views.video_post_edit_data_api, name="video_post_edit_data_api"),
    path("api/videos/<int:pk>/update/", video_views.video_post_update_api, name="video_post_update_api"),
]
