export interface paths {
    "/api/v1/batches": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Batches */
        get: operations["batches_api_v1_batches_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/batches/{batch}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Task */
        get: operations["task_api_v1_batches__batch__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/batches/{batch}/editor/{action}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Editor */
        post: operations["editor_api_v1_batches__batch__editor__action__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/batches/{batch}/revisions/{revision}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Version */
        get: operations["version_api_v1_batches__batch__revisions__revision__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/batches/{batch}/{action}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Change Task */
        post: operations["change_task_api_v1_batches__batch___action__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/calculation-jobs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Jobs */
        get: operations["jobs_api_v1_calculation_jobs_get"];
        put?: never;
        /** Submit */
        post: operations["submit_api_v1_calculation_jobs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/calculation-jobs/{jid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Status */
        get: operations["status_api_v1_calculation_jobs__jid__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/calculation-jobs/{jid}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Cancel */
        post: operations["cancel_api_v1_calculation_jobs__jid__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/calculation-jobs/{jid}/resume": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Resume */
        post: operations["resume_api_v1_calculation_jobs__jid__resume_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Datasets */
        get: operations["list_datasets_api_v1_datasets_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets/review": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Review Draft */
        post: operations["review_draft_api_v1_datasets_review_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets/review/export": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Export Review */
        post: operations["export_review_api_v1_datasets_review_export_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets/suppliers": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Suppliers */
        get: operations["suppliers_api_v1_datasets_suppliers_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets/temperatures": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Temperatures */
        get: operations["temperatures_api_v1_datasets_temperatures_get"];
        /** Update Temperatures */
        put: operations["update_temperatures_api_v1_datasets_temperatures_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets/validate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Validate */
        post: operations["validate_api_v1_datasets_validate_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets/{kind}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Clear Dataset */
        delete: operations["clear_dataset_api_v1_datasets__kind__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets/{kind}/export": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Export Master */
        get: operations["export_master_api_v1_datasets__kind__export_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets/{kind}/import": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Import Dataset */
        post: operations["import_dataset_api_v1_datasets__kind__import_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets/{kind}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Preview Dataset */
        get: operations["preview_dataset_api_v1_datasets__kind__preview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets/{kind}/rows": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Add Row */
        post: operations["add_row_api_v1_datasets__kind__rows_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/datasets/{kind}/rows/{index}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Row */
        delete: operations["delete_row_api_v1_datasets__kind__rows__index__delete"];
        options?: never;
        head?: never;
        /** Edit Row */
        patch: operations["edit_row_api_v1_datasets__kind__rows__index__patch"];
        trace?: never;
    };
    "/api/v1/drafts/master/content": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Master Content */
        get: operations["master_content_api_v1_drafts_master_content_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/drafts/master/index": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Master Index */
        get: operations["master_index_api_v1_drafts_master_index_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/drafts/{kind}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Drafts */
        get: operations["drafts_api_v1_drafts__kind__get"];
        /** Save Draft */
        put: operations["save_draft_api_v1_drafts__kind__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/governance": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Status */
        get: operations["status_api_v1_governance_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/governance/master/{kind}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** History */
        get: operations["history_api_v1_governance_master__kind__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/governance/master/{kind}/{step}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Publish */
        post: operations["publish_api_v1_governance_master__kind___step__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/governance/plans/{sid}/{action}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Change Plan */
        post: operations["change_plan_api_v1_governance_plans__sid___action__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Health */
        get: operations["health_api_v1_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/master": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Master Center */
        get: operations["master_center_api_v1_master_get"];
        /** Save Center */
        put: operations["save_center_api_v1_master_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/master/duration-impact": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Preview Duration */
        post: operations["preview_duration_api_v1_master_duration_impact_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/master/logs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Master Logs */
        get: operations["master_logs_api_v1_master_logs_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/master/page": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Quote Page */
        post: operations["quote_page_api_v1_master_page_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/master/{tab}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Preview Center */
        post: operations["preview_center_api_v1_master__tab__preview_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/master/{tab}/template": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Center Template */
        get: operations["center_template_api_v1_master__tab__template_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orders": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Orders */
        get: operations["list_orders_api_v1_orders_get"];
        /** Update Orders */
        put: operations["update_orders_api_v1_orders_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orders/dimensions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Set Dimensions */
        put: operations["set_dimensions_api_v1_orders_dimensions_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orders/import": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Import Orders */
        post: operations["import_orders_api_v1_orders_import_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orders/sample": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Load Sample Orders */
        post: operations["load_sample_orders_api_v1_orders_sample_post"];
        /** Exit Sample */
        delete: operations["exit_sample_api_v1_orders_sample_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orders/template": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Order Template */
        get: operations["order_template_api_v1_orders_template_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/packing-jobs/{job_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Job Status */
        get: operations["job_status_api_v1_packing_jobs__job_id__get"];
        put?: never;
        post?: never;
        /** Cancel Job */
        delete: operations["cancel_job_api_v1_packing_jobs__job_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/packing-jobs/{job_id}/plans": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Job Plans */
        get: operations["job_plans_api_v1_packing_jobs__job_id__plans_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/packing-jobs/{job_id}/plans/{plan_id}/bins/{bin_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Job Bin */
        get: operations["job_bin_api_v1_packing_jobs__job_id__plans__plan_id__bins__bin_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/packing-jobs/{job_id}/plans/{plan_id}/original": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Job Original */
        get: operations["job_original_api_v1_packing_jobs__job_id__plans__plan_id__original_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/preferences": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Preferences */
        get: operations["get_preferences_api_v1_preferences_get"];
        /** Put Preferences */
        put: operations["put_preferences_api_v1_preferences_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/reports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Recent Reports */
        get: operations["recent_reports_api_v1_reports_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/reports/{simulation_id}/{kind}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Download Report */
        get: operations["download_report_api_v1_reports__simulation_id___kind__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/session": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Session */
        get: operations["get_session_api_v1_session_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/session/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Login */
        post: operations["login_api_v1_session_login_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/session/logout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Logout */
        post: operations["logout_api_v1_session_logout_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/session/register": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Register */
        post: operations["register_api_v1_session_register_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/shutdown": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Shutdown */
        post: operations["shutdown_api_v1_shutdown_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/simulations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create Simulation */
        post: operations["create_simulation_api_v1_simulations_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/simulations/{simulation_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Simulation */
        get: operations["get_simulation_api_v1_simulations__simulation_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/simulations/{simulation_id}/commit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Commit Simulation */
        post: operations["commit_simulation_api_v1_simulations__simulation_id__commit_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/simulations/{simulation_id}/exports/{kind}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Export Simulation */
        get: operations["export_simulation_api_v1_simulations__simulation_id__exports__kind__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/simulations/{simulation_id}/orders/{order_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Save Adjustment */
        patch: operations["save_adjustment_api_v1_simulations__simulation_id__orders__order_id__patch"];
        trace?: never;
    };
    "/api/v1/simulations/{simulation_id}/orders/{order_id}/discard": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Discard Adjustment */
        post: operations["discard_adjustment_api_v1_simulations__simulation_id__orders__order_id__discard_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/simulations/{simulation_id}/orders/{order_id}/packing-jobs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start Job */
        post: operations["start_job_api_v1_simulations__simulation_id__orders__order_id__packing_jobs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/simulations/{simulation_id}/orders/{order_id}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Preview Adjustment */
        post: operations["preview_adjustment_api_v1_simulations__simulation_id__orders__order_id__preview_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/simulations/{simulation_id}/orders/{order_id}/recalculate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Recalculate */
        post: operations["recalculate_api_v1_simulations__simulation_id__orders__order_id__recalculate_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/simulations/{simulation_id}/selection": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Choose Tickets */
        put: operations["choose_tickets_api_v1_simulations__simulation_id__selection_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/simulations/{simulation_id}/shipment": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Shipment Summary */
        post: operations["shipment_summary_api_v1_simulations__simulation_id__shipment_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/simulations/{simulation_id}/validation": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Validate Simulation */
        get: operations["validate_simulation_api_v1_simulations__simulation_id__validation_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/templates/{kind}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Download Template */
        get: operations["download_template_api_v1_templates__kind__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** AdjustmentRequest */
        AdjustmentRequest: {
            /**
             * Draft Id
             * @default null
             */
            draft_id: string | null;
            /** Expected Revision */
            expected_revision: number;
            /**
             * Reason
             * @default
             */
            reason: string;
            /** Segments */
            segments?: components["schemas"]["SegmentAdjustment"][];
            /**
             * Supplier Id
             * @default null
             */
            supplier_id: string | null;
        };
        /** AdjustmentResult */
        AdjustmentResult: {
            /** Changed */
            changed: boolean;
            cost_summary: components["schemas"]["CostSummary"];
            order: components["schemas"]["OrderResult"];
            /** Revision */
            revision: number;
        };
        /** Body_add_row_api_v1_datasets__kind__rows_post */
        Body_add_row_api_v1_datasets__kind__rows_post: {
            /** Expected Version */
            expected_version: number;
            /** Values */
            values: string[];
        };
        /** Body_delete_row_api_v1_datasets__kind__rows__index__delete */
        Body_delete_row_api_v1_datasets__kind__rows__index__delete: {
            /** Before */
            before: string[];
            /** Expected Version */
            expected_version: number;
        };
        /** Body_edit_row_api_v1_datasets__kind__rows__index__patch */
        Body_edit_row_api_v1_datasets__kind__rows__index__patch: {
            /** Before */
            before: string[];
            /** Expected Version */
            expected_version?: number | null;
            /** Values */
            values: string[];
        };
        /** Body_export_review_api_v1_datasets_review_export_post */
        Body_export_review_api_v1_datasets_review_export_post: {
            /** Origin */
            origin: string;
            /** Rows */
            rows: components["schemas"]["ReviewLine"][];
            /** Suppliers */
            suppliers: string[];
        };
        /** Body_import_dataset_api_v1_datasets__kind__import_post */
        Body_import_dataset_api_v1_datasets__kind__import_post: {
            /** Files */
            files: string[];
        };
        /** Body_import_orders_api_v1_orders_import_post */
        Body_import_orders_api_v1_orders_import_post: {
            /** File */
            file: string[];
        };
        /** Body_preview_center_api_v1_master__tab__preview_post */
        Body_preview_center_api_v1_master__tab__preview_post: {
            /**
             * File
             * Format: binary
             */
            file: string;
        };
        /** Body_preview_duration_api_v1_master_duration_impact_post */
        Body_preview_duration_api_v1_master_duration_impact_post: {
            /** Geo */
            geo?: {
                [key: string]: string;
            }[] | null;
            limit: components["schemas"]["DurationLimit-Input"];
            quote_changes?: components["schemas"]["QuoteChanges"] | null;
            /** Quotes */
            quotes?: {
                [key: string]: string;
            }[] | null;
            /** Revision */
            revision: string;
        };
        /** Body_review_draft_api_v1_datasets_review_post */
        Body_review_draft_api_v1_datasets_review_post: {
            /** Origin */
            origin: string;
            /** Rows */
            rows: components["schemas"]["ReviewLine"][];
            /** Suppliers */
            suppliers: string[];
        };
        /** Body_save_center_api_v1_master_put */
        Body_save_center_api_v1_master_put: {
            /** Data */
            data?: {
                [key: string]: {
                    [key: string]: string;
                }[];
            } | null;
            /** Imported Keys */
            imported_keys?: {
                [key: string]: string[];
            } | null;
            quote_changes?: components["schemas"]["QuoteChanges"] | null;
            /** Revision */
            revision: string;
            settings?: components["schemas"]["CalculationSettings"] | null;
        };
        /** Body_update_temperatures_api_v1_datasets_temperatures_put */
        Body_update_temperatures_api_v1_datasets_temperatures_put: {
            /** Before */
            before: string[];
            /** Values */
            values: string[];
        };
        /** BoxOption */
        BoxOption: {
            /** Box Id */
            box_id: string;
            /**
             * Capacity
             * @default null
             */
            capacity: number | null;
            /**
             * Label
             * @default
             */
            label: string;
        };
        /** BoxPart */
        BoxPart: {
            /** Box Id */
            box_id: string;
            /** Count */
            count: number;
            /**
             * Unit Price
             * @default null
             */
            unit_price: string | null;
        };
        /** BoxRule */
        BoxRule: {
            /** Box */
            box: string;
            /**
             * Max Offset Mm
             * @default null
             */
            max_offset_mm: number | null;
            /**
             * Max Payload G
             * @default null
             */
            max_payload_g: number | null;
            /**
             * Reserved Height Mm
             * @default 0
             */
            reserved_height_mm: number;
            /** Supplier */
            supplier: string;
            /** Temperature */
            temperature: string;
        };
        /** CalculationSettings */
        CalculationSettings: {
            /**
             * Alpha
             * @default 0.80
             */
            alpha: number | string;
            /**
             * Mode
             * @default enforce_3d
             * @enum {string}
             */
            mode: "scalar" | "preview_3d" | "shadow_3d" | "enforce_3d";
            rules?: components["schemas"]["PackingRules-Input"];
            /**
             * Strategy
             * @default cost
             * @constant
             */
            strategy: "cost";
        };
        /** CarrierSummary */
        CarrierSummary: {
            /**
             * Amount
             * @example 123.45
             */
            amount: string;
            /** Boxes */
            boxes: number;
            /** Count */
            count: number;
            /** Supplier */
            supplier: string;
        };
        /** Change */
        Change: {
            /**
             * Action
             * @enum {string}
             */
            action: "disable" | "enable" | "restore";
            /** Preview */
            preview?: string | null;
            /** Revision */
            revision: string;
            /** Target */
            target: string;
        };
        /** CommitResult */
        CommitResult: {
            /** Committed At */
            committed_at: string;
            /** Simulation Id */
            simulation_id: string;
            /** Valid */
            valid: boolean;
        };
        /**
         * ContractQuote
         * @description 按各家可执行方案核实的整票合同价。缺少可比报价时保留原因。
         */
        ContractQuote: {
            /** Amount */
            amount: string | null;
            /** In Pool */
            in_pool: boolean;
            /** Reason */
            reason: string;
            /** Supplier Id */
            supplier_id: string;
        };
        /** CostSummary */
        CostSummary: {
            /** Benchmark Count */
            benchmark_count: number;
            /** Benchmark Mean */
            benchmark_mean: string | null;
            /** Benchmark Saving */
            benchmark_saving: string | null;
            /** Blocked */
            blocked: number;
            /** Covered */
            covered: number;
            /** Current */
            current: string;
            /** Incomplete Selected */
            incomplete_selected: number;
            /** Manual Released */
            manual_released: number;
            /** No Plan */
            no_plan: number;
            /** Orders */
            orders: components["schemas"]["OrderCost"][];
            /** Pool Alternative */
            pool_alternative: string | null;
            /** Pool Count */
            pool_count: number;
            /** Pool Difference */
            pool_difference: string | null;
            /** Total */
            total: number;
        };
        /** Credentials */
        Credentials: {
            /**
             * Password
             * Format: password
             */
            password: string;
            /** Username */
            username: string;
        };
        /**
         * DatasetKind
         * @enum {string}
         */
        DatasetKind: "quotes" | "geo" | "pv" | "cap";
        /** DatasetPreview */
        DatasetPreview: {
            /** Columns */
            columns: string[];
            kind: components["schemas"]["DatasetKind"];
            /** Page Size */
            page_size: number;
            /** Rows */
            rows: string[][];
            /** Total */
            total: number;
            /** Version */
            version: number;
        };
        /** DatasetStatus */
        DatasetStatus: {
            /**
             * Available Count
             * @default 0
             */
            available_count: number;
            /**
             * Blocked Count
             * @default 0
             */
            blocked_count: number;
            /** Columns */
            columns: string[];
            /**
             * Disabled Count
             * @default 0
             */
            disabled_count: number;
            kind: components["schemas"]["DatasetKind"];
            /** Label */
            label: string;
            /**
             * Loaded
             * @default false
             */
            loaded: boolean;
            /**
             * Required
             * @default false
             */
            required: boolean;
            /**
             * Row Count
             * @default 0
             */
            row_count: number;
            /**
             * Source
             * @default null
             */
            source: string | null;
            /**
             * Updated At
             * @default null
             */
            updated_at: string | null;
            /** Version */
            version: number;
        };
        /** DatasetStatusResponse */
        DatasetStatusResponse: {
            /**
             * Box Count
             * @default 0
             */
            box_count: number;
            /** Datasets */
            datasets: components["schemas"]["DatasetStatus"][];
            /**
             * Master Revision
             * @default null
             */
            master_revision: string | null;
            /** Missing */
            missing: components["schemas"]["DatasetKind"][];
            order_summary: components["schemas"]["OrderSummary"];
            /**
             * Origins
             * @default []
             */
            origins: string[];
            /**
             * Sample Mode
             * @default false
             */
            sample_mode: boolean;
            /**
             * Sap Count
             * @default 0
             */
            sap_count: number;
            /** Suppliers */
            suppliers: string[];
            /** Temperatures */
            temperatures: string[];
            /** Workspace Id */
            workspace_id: string;
        };
        /** DimensionInput */
        DimensionInput: {
            /** Height Mm */
            height_mm: string;
            /** Length Mm */
            length_mm: string;
            /** Width Mm */
            width_mm: string;
        };
        /** DimensionItem */
        DimensionItem: {
            /** Conflict */
            conflict: boolean;
            /** Height Mm */
            height_mm: string;
            /** Known */
            known: boolean;
            /** Length Mm */
            length_mm: string;
            /** Line Numbers */
            line_numbers: number[];
            /** Name */
            name: string;
            /** Sap Code */
            sap_code: string;
            /** Temperature */
            temperature: string;
            /** Temporary */
            temporary: boolean;
            /** Ticket Count */
            ticket_count: number;
            /** Unit */
            unit: string;
            /** Width Mm */
            width_mm: string;
        };
        /** DimensionUpdate */
        DimensionUpdate: {
            /**
             * Action
             * @enum {string}
             */
            action: "temporary" | "clear" | "publish";
            dimensions?: components["schemas"]["DimensionInput"] | null;
            /**
             * Name
             * @default
             */
            name: string;
            /** Product Version */
            product_version: number;
            /** Revision */
            revision: number;
            /** Sap Code */
            sap_code: string;
            /**
             * Temperature
             * @default
             */
            temperature: string;
        };
        /** DiscardRequest */
        DiscardRequest: {
            /** Draft Id */
            draft_id: string;
            /** Expected Revision */
            expected_revision: number;
        };
        /** Draft */
        Draft: {
            /** Base */
            base: string;
            /** Payload */
            payload: {
                [key: string]: unknown;
            } | null;
            /**
             * Preserve
             * @default false
             */
            preserve: boolean;
            /** Revision */
            revision: number;
        };
        /** DurationBox */
        DurationBox: {
            /** Box */
            box: string;
            /** Supplier */
            supplier: string;
        };
        /** DurationLimit */
        DurationLimit: {
            /**
             * Enabled
             * @default false
             */
            enabled: boolean;
            /** Rules */
            rules?: components["schemas"]["DurationRule"][];
        };
        /** DurationLimit */
        "DurationLimit-Input": {
            /**
             * Enabled
             * @default false
             */
            enabled: boolean;
            /** Rules */
            rules?: components["schemas"]["DurationRule-Input"][];
        };
        /** DurationLimit */
        "DurationLimit-Output": {
            /**
             * Enabled
             * @default false
             */
            enabled: boolean;
            /** Rules */
            rules?: components["schemas"]["DurationRule-Output"][];
        };
        /** DurationRule */
        DurationRule: {
            /** Boxes */
            boxes: components["schemas"]["DurationBox"][];
            /**
             * Enabled
             * @default true
             */
            enabled: boolean;
            /** Hours */
            hours: number | string;
            /**
             * Operator
             * @enum {string}
             */
            operator: "gt" | "ge" | "eq" | "ne" | "lt" | "le" | "between" | "open" | "left_open" | "right_open";
            /**
             * Upper Hours
             * @default null
             */
            upper_hours: number | string | null;
        };
        /** DurationRule */
        "DurationRule-Input": {
            /** Boxes */
            boxes: components["schemas"]["DurationBox"][];
            /**
             * Enabled
             * @default true
             */
            enabled: boolean;
            /** Hours */
            hours: number | string;
            /**
             * Operator
             * @enum {string}
             */
            operator: "gt" | "ge" | "eq" | "ne" | "lt" | "le" | "between" | "open" | "left_open" | "right_open";
            /** Upper Hours */
            upper_hours?: number | string | null;
        };
        /** DurationRule */
        "DurationRule-Output": {
            /** Boxes */
            boxes: components["schemas"]["DurationBox"][];
            /**
             * Enabled
             * @default true
             */
            enabled: boolean;
            /** Hours */
            hours: string;
            /**
             * Operator
             * @enum {string}
             */
            operator: "gt" | "ge" | "eq" | "ne" | "lt" | "le" | "between" | "open" | "left_open" | "right_open";
            /** Upper Hours */
            upper_hours?: string | null;
        };
        /** ErrorDetail */
        ErrorDetail: {
            /**
             * Field
             * @default
             */
            field: string;
            /**
             * Row
             * @default null
             */
            row: number | null;
            /**
             * Value
             * @default null
             */
            value: unknown;
        };
        /** ErrorResponse */
        ErrorResponse: {
            /** Code */
            code: string;
            /** Details */
            details?: components["schemas"]["ErrorDetail"][];
            /** Message */
            message: string;
            /**
             * Request Id
             * @default
             */
            request_id: string;
        };
        /**
         * ExportKind
         * @enum {string}
         */
        ExportKind: "simulation" | "appointment" | "remaining" | "zip";
        /** ExportRequest */
        ExportRequest: {
            kind: components["schemas"]["ExportKind"];
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** HealthResponse */
        HealthResponse: {
            /** Status */
            status: string;
            /** Version */
            version: string;
        };
        /** ImportResult */
        ImportResult: {
            /** Added Temperatures */
            added_temperatures?: string[];
            /** Imported */
            imported: number;
            kind: components["schemas"]["DatasetKind"];
            /** Replaced */
            replaced: boolean;
            /** Warnings */
            warnings?: string[];
        };
        /** Job */
        Job: {
            /** Attempt */
            attempt: number;
            /** Batch */
            batch: string;
            /**
             * Confirmed
             * @default false
             */
            confirmed: boolean;
            /** Created */
            created: number;
            /** Deferred Count */
            deferred_count?: number | null;
            /**
             * Draft Count
             * @default 0
             */
            draft_count: number;
            /** Engine */
            engine: string;
            /** Finished */
            finished: number | null;
            /** Id */
            id: string;
            /** Included Count */
            included_count?: number | null;
            /** Master */
            master: string;
            /** Message */
            message: string | null;
            /** Number */
            number: string;
            /** Plan Number */
            plan_number?: string | null;
            /** Position */
            position: number | null;
            /** Revision */
            revision: number;
            /** Stale */
            stale: boolean;
            /** Started */
            started: number | null;
            /** Status */
            status: string;
            /** Supplier Count */
            supplier_count?: number | null;
        };
        /** LayerSummary */
        LayerSummary: {
            /** Count */
            count: number;
            /** Coverage */
            coverage: number;
            /** Regions */
            regions: number;
            /** Z Mm */
            z_mm: number;
        };
        /** LayoutMetrics */
        LayoutMetrics: {
            /** Adjacent Step Mm */
            adjacent_step_mm?: number;
            /** Center Height Mm */
            center_height_mm?: number;
            /** Center Of Gravity Mm */
            center_of_gravity_mm?: [
                number,
                number,
                number
            ];
            /** Column Height Spread Mm */
            column_height_spread_mm?: number;
            /** Compactness */
            compactness?: number;
            /** Floor Count */
            floor_count?: number;
            /** Floor Ratio */
            floor_ratio?: number;
            /** Height Mm */
            height_mm?: number;
            /** Isolated Upper Count */
            isolated_upper_count?: number;
            /** Lateral Clearance Mm */
            lateral_clearance_mm?: number;
            /** Layer Count */
            layer_count?: number;
            /** Layer Inset */
            layer_inset?: number;
            /** Layers */
            layers?: components["schemas"]["LayerSummary"][];
            /** Max Stack Layers */
            max_stack_layers?: number;
            /** Offset Mm */
            offset_mm?: number;
            /** Rotation Changes */
            rotation_changes?: number;
            /** Side Contact Ratio */
            side_contact_ratio?: number;
            /** Uneven Heights */
            uneven_heights?: number;
        };
        /** Login */
        Login: {
            /**
             * Password
             * Format: password
             */
            password: string;
            /**
             * Remember
             * @default false
             */
            remember: boolean;
            /** Username */
            username: string;
        };
        /** OrderCost */
        OrderCost: {
            /** Benchmark Mean */
            benchmark_mean: string | null;
            /** Benchmark Saving */
            benchmark_saving: string | null;
            /** Current */
            current: string | null;
            /** Manual */
            manual: boolean;
            /** Order Id */
            order_id: string;
            /** Pool Alternative */
            pool_alternative: string | null;
            /** Pool Alternative Suppliers */
            pool_alternative_suppliers: string[];
            /** Pool Difference */
            pool_difference: string | null;
            /** Quotes */
            quotes: components["schemas"]["ContractQuote"][];
        };
        /**
         * OrderDraftRow
         * @description 可核对、修改的原始单元格。业务必填项允许暂时为空。
         */
        OrderDraftRow: {
            /**
             * Arrival Time
             * @default
             */
            arrival_time: string;
            /**
             * Attachment
             * @default
             */
            attachment: string;
            /**
             * Backup Contact
             * @default
             */
            backup_contact: string;
            /**
             * Backup Receiver
             * @default
             */
            backup_receiver: string;
            /** Center Id */
            center_id: string;
            /** Center Sap */
            center_sap: string;
            /**
             * Creator
             * @default
             */
            creator: string;
            /**
             * Creator Dept
             * @default
             */
            creator_dept: string;
            /**
             * Creator Dept Tree
             * @default
             */
            creator_dept_tree: string;
            /**
             * Creator Email
             * @default
             */
            creator_email: string;
            /**
             * Creator Manager
             * @default
             */
            creator_manager: string;
            /**
             * Creator Title
             * @default
             */
            creator_title: string;
            /** Drug Name */
            drug_name: string;
            /** Drug Sap */
            drug_sap: string;
            /**
             * Expiry Requirement
             * @default
             */
            expiry_requirement: string;
            /**
             * Hospital Address
             * @default
             */
            hospital_address: string;
            /** Hospital City */
            hospital_city: string;
            /** Hospital Name */
            hospital_name: string;
            /**
             * Irt Order
             * @default
             */
            irt_order: string;
            /**
             * Logistics Review
             * @default
             */
            logistics_review: string;
            /**
             * Package Batch
             * @default
             */
            package_batch: string;
            /**
             * Parent Record
             * @default
             */
            parent_record: string;
            /** Plan Id */
            plan_id: string;
            /** Qty */
            qty: string | number;
            /**
             * Receiver
             * @default
             */
            receiver: string;
            /**
             * Receiver Phone
             * @default
             */
            receiver_phone: string;
            /**
             * Serial Requirement
             * @default
             */
            serial_requirement: string;
            /**
             * Special Requirement
             * @default
             */
            special_requirement: string;
            /**
             * Submit Time
             * @default
             */
            submit_time: string;
            /**
             * Submitter
             * @default
             */
            submitter: string;
            /**
             * Unique Value
             * @default
             */
            unique_value: string;
            /** Unit */
            unit: string;
            /**
             * Update Time
             * @default
             */
            update_time: string;
            /**
             * Updater
             * @default
             */
            updater: string;
            /** Zone Raw */
            zone_raw: string;
        };
        /** OrderImportRequest */
        OrderImportRequest: {
            /** Rows */
            rows: components["schemas"]["OrderRow"][];
        };
        /** OrderImportResult */
        OrderImportResult: {
            /**
             * Batch Id
             * @default null
             */
            batch_id: string | null;
            /** Imported */
            imported: number;
            /** Orders */
            orders: components["schemas"]["OrderDraftRow"][];
            /**
             * Sheet
             * @default
             */
            sheet: string;
            /** Source Rows */
            source_rows?: number[];
            /** Warnings */
            warnings?: string[];
        };
        /** OrderIssue */
        OrderIssue: {
            /**
             * Field
             * @enum {string}
             */
            field: "drug_sap" | "unit" | "hospital_city" | "zone_raw" | "hospital_address" | "arrival_time";
            /** Master */
            master: ("pv" | "quotes" | "geo" | "zones") | null;
            /** Message */
            message: string;
            /** Row */
            row: number;
        };
        /** OrderLineResult */
        OrderLineResult: {
            /** Drug Name */
            drug_name: string;
            /** Qty */
            qty: string;
            /** Row Span */
            row_span: number;
            /** Row Start */
            row_start: number;
            /** Sap Code */
            sap_code: string;
            /** @default null */
            temporary_dimensions: components["schemas"]["DimensionInput"] | null;
            /** Unit Id */
            unit_id: string;
            /** Zone Label */
            zone_label: string;
        };
        /** OrderListResponse */
        OrderListResponse: {
            /** Dimension Items */
            dimension_items?: components["schemas"]["DimensionItem"][];
            /**
             * Filename
             * @default
             */
            filename: string;
            /**
             * Number
             * @default
             */
            number: string;
            /**
             * Origin
             * @default 苏州
             */
            origin: string;
            /**
             * Product Version
             * @default 0
             */
            product_version: number;
            /**
             * Revision
             * @default 0
             */
            revision: number;
            /** Rows */
            rows: components["schemas"]["OrderDraftRow"][];
            /**
             * Sheet
             * @default
             */
            sheet: string;
            /** Source Rows */
            source_rows?: number[];
            /** Suppliers */
            suppliers?: string[];
            /** Warnings */
            warnings?: string[];
        };
        /**
         * OrderPatch
         * @description 单票编辑意图；后端校验后生成新的权威状态。
         */
        OrderPatch: {
            /** Values */
            values: {
                [key: string]: string | number;
            };
        };
        /** OrderResult */
        OrderResult: {
            /**
             * Applicant
             * @default
             */
            applicant: string;
            /**
             * Center Id
             * @default
             */
            center_id: string;
            /**
             * Cost Review Reason
             * @default null
             */
            cost_review_reason: string | null;
            /**
             * Current Amount
             * @default null
             */
            current_amount: string | null;
            /**
             * Draft Id
             * @default null
             */
            draft_id: string | null;
            /**
             * Hospital City
             * @default
             */
            hospital_city: string;
            /**
             * Hospital Name
             * @default
             */
            hospital_name: string;
            /**
             * Manual Changes
             * @description 本票人工修改的字段及首次推荐值
             */
            manual_changes?: {
                [key: string]: string;
            };
            /**
             * Minimum Cost Confirmed
             * @default null
             */
            minimum_cost_confirmed: boolean | null;
            /** Order Id */
            order_id: string;
            /**
             * Plan No
             * @default
             */
            plan_no: string;
            /** Proposals */
            proposals: components["schemas"]["SupplierProposal"][];
            /**
             * Revision
             * @default 0
             */
            revision: number;
            /** Rows */
            rows: components["schemas"]["OrderLineResult"][];
            /**
             * Selected Supplier Id
             * @default null
             */
            selected_supplier_id: string | null;
            /** @default recommended_auto */
            selection_source: components["schemas"]["SelectionSource"];
            /** Source Order */
            source_order: number;
            status: components["schemas"]["OrderStatus"];
        };
        /**
         * OrderRow
         * @description 提交测算时的 35 列订单。数量必须为正整数，禁止静默截断。
         */
        OrderRow: {
            /**
             * Arrival Time
             * @default
             */
            arrival_time: string;
            /**
             * Attachment
             * @default
             */
            attachment: string;
            /**
             * Backup Contact
             * @default
             */
            backup_contact: string;
            /**
             * Backup Receiver
             * @default
             */
            backup_receiver: string;
            /** Center Id */
            center_id: string;
            /** Center Sap */
            center_sap: string;
            /**
             * Creator
             * @default
             */
            creator: string;
            /**
             * Creator Dept
             * @default
             */
            creator_dept: string;
            /**
             * Creator Dept Tree
             * @default
             */
            creator_dept_tree: string;
            /**
             * Creator Email
             * @default
             */
            creator_email: string;
            /**
             * Creator Manager
             * @default
             */
            creator_manager: string;
            /**
             * Creator Title
             * @default
             */
            creator_title: string;
            /** Drug Name */
            drug_name: string;
            /** Drug Sap */
            drug_sap: string;
            /**
             * Expiry Requirement
             * @default
             */
            expiry_requirement: string;
            /**
             * Hospital Address
             * @default
             */
            hospital_address: string;
            /** Hospital City */
            hospital_city: string;
            /** Hospital Name */
            hospital_name: string;
            /**
             * Irt Order
             * @default
             */
            irt_order: string;
            /**
             * Logistics Review
             * @default
             */
            logistics_review: string;
            /**
             * Package Batch
             * @default
             */
            package_batch: string;
            /**
             * Parent Record
             * @default
             */
            parent_record: string;
            /** Plan Id */
            plan_id: string;
            /** Qty */
            qty: number;
            /**
             * Receiver
             * @default
             */
            receiver: string;
            /**
             * Receiver Phone
             * @default
             */
            receiver_phone: string;
            /**
             * Serial Requirement
             * @default
             */
            serial_requirement: string;
            /**
             * Special Requirement
             * @default
             */
            special_requirement: string;
            /**
             * Submit Time
             * @default
             */
            submit_time: string;
            /**
             * Submitter
             * @default
             */
            submitter: string;
            /**
             * Unique Value
             * @default
             */
            unique_value: string;
            /** Unit */
            unit: string;
            /**
             * Update Time
             * @default
             */
            update_time: string;
            /**
             * Updater
             * @default
             */
            updater: string;
            /** Zone Raw */
            zone_raw: string;
        };
        /** OrderRowsUpdate */
        OrderRowsUpdate: {
            /**
             * Origin
             * @default null
             */
            origin: string | null;
            /**
             * Revision
             * @default null
             */
            revision: number | null;
            /** Rows */
            rows: components["schemas"]["OrderDraftRow"][];
            /**
             * Suppliers
             * @default null
             */
            suppliers: string[] | null;
        };
        /** OrderStatus */
        OrderStatus: {
            /**
             * Complete
             * @default false
             */
            complete: boolean;
            /** @default default */
            kind: components["schemas"]["StatusKind"];
            /**
             * Manual Released
             * @default false
             */
            manual_released: boolean;
            /** Text */
            text: string;
        };
        /** OrderSummary */
        OrderSummary: {
            /** Filename */
            filename: string;
            /** Revision */
            revision: number;
            /** Row Count */
            row_count: number;
            /** Ticket Count */
            ticket_count: number;
        };
        /** PackingBinDetail */
        PackingBinDetail: {
            /** Billing Volume L */
            billing_volume_l: string;
            /** Bin Id */
            bin_id: string;
            /** Box Type */
            box_type: string;
            /** Checks */
            checks: {
                [key: string]: string;
            };
            /** Engine */
            engine: string;
            /** Inner Size Mm */
            inner_size_mm: [
                number,
                number,
                number
            ];
            /** Layout Source */
            layout_source?: string;
            /** Layout Warning */
            layout_warning?: string;
            /** Layouts */
            layouts?: {
                [key: string]: components["schemas"]["PackingLayout"];
            };
            metrics: components["schemas"]["PackingMetrics"];
            /** Placements */
            placements: components["schemas"]["PackingPlacement"][];
            /** Preview Rank */
            preview_rank?: number[];
            /** Recommended Mode */
            recommended_mode?: string;
            /** Revision */
            revision: number;
            /** Schema Version */
            schema_version: string;
            /** Search Depth */
            search_depth?: number;
            /** Sequence Mode */
            sequence_mode: string;
            /** Temperature */
            temperature: string;
            /** Unit Price */
            unit_price: string | null;
        };
        /** PackingBinSummary */
        PackingBinSummary: {
            /** Billing Volume L */
            billing_volume_l: string;
            /** Bin Id */
            bin_id: string;
            /** Box Type */
            box_type: string;
            /** Checks */
            checks: {
                [key: string]: string;
            };
            /** Inner Size Mm */
            inner_size_mm: [
                number,
                number,
                number
            ];
            metrics: components["schemas"]["PackingMetrics"];
            /** Sequence Mode */
            sequence_mode: string;
            /** Temperature */
            temperature: string;
            /** Unit Price */
            unit_price: string | null;
        };
        /**
         * PackingFailure
         * @description 有匹配合同报价，但没有通过装箱校验的温区。
         */
        PackingFailure: {
            /** Code */
            code: string;
            /** Message */
            message: string;
            /**
             * Termination
             * @default null
             */
            termination: string | null;
        };
        /** PackingJobCreated */
        PackingJobCreated: {
            /** Job Id */
            job_id: string;
        };
        /** PackingJobStatus */
        PackingJobStatus: {
            /** Elapsed Ms */
            elapsed_ms: number | null;
            /** Job Id */
            job_id: string;
            /** Message */
            message: string | null;
            /** Progress */
            progress: number;
            /** Revision */
            revision: number;
            /**
             * Status
             * @enum {string}
             */
            status: "RUNNING" | "DONE" | "ERROR";
        };
        /** PackingLayout */
        PackingLayout: {
            /** Layout Source */
            layout_source?: string;
            metrics: components["schemas"]["LayoutMetrics"];
            /** Placements */
            placements: components["schemas"]["PackingPlacement"][];
        };
        /** PackingMetrics */
        PackingMetrics: {
            /** Adjacent Step Mm */
            adjacent_step_mm?: number;
            /** Center Height Mm */
            center_height_mm?: number;
            /** Center Of Gravity Mm */
            center_of_gravity_mm?: [
                number,
                number,
                number
            ];
            /** Column Height Spread Mm */
            column_height_spread_mm?: number;
            /** Compactness */
            compactness?: number;
            /** Effective Utilization */
            effective_utilization: number;
            /** Floor Count */
            floor_count?: number;
            /** Floor Ratio */
            floor_ratio?: number;
            /** Geometric Utilization */
            geometric_utilization: number;
            /** Height Mm */
            height_mm?: number;
            /** Isolated Upper Count */
            isolated_upper_count?: number;
            /** Lateral Clearance Mm */
            lateral_clearance_mm?: number;
            /** Layer Count */
            layer_count?: number;
            /** Layer Inset */
            layer_inset?: number;
            /** Layers */
            layers?: components["schemas"]["LayerSummary"][];
            /** Max Stack Layers */
            max_stack_layers?: number;
            /** Offset Mm */
            offset_mm?: number;
            /** Packed Count */
            packed_count: number;
            /** Packed Volume L */
            packed_volume_l: number;
            /** Packed Weight G */
            packed_weight_g?: number;
            /** Rotation Changes */
            rotation_changes?: number;
            /** Side Contact Ratio */
            side_contact_ratio?: number;
            /** Uneven Heights */
            uneven_heights?: number;
        };
        /** PackingPlacement */
        PackingPlacement: {
            /** Instance Id */
            instance_id: string;
            /** Oriented Size Mm */
            oriented_size_mm: [
                number,
                number,
                number
            ];
            /** Position Mm */
            position_mm: [
                number,
                number,
                number
            ];
            /** Rotation */
            rotation: string;
            /** Sap Code */
            sap_code: string;
            /** Step */
            step: number;
            /** Supported By */
            supported_by: string[];
        };
        /** PackingPlanSummary */
        PackingPlanSummary: {
            /** Alternative */
            alternative?: boolean;
            /** Amount */
            amount: string | null;
            /** Bins */
            bins: components["schemas"]["PackingBinSummary"][];
            /** Message */
            message?: string;
            /** Plan Id */
            plan_id: string;
            /** Selected */
            selected: boolean;
            /** Status */
            status: string;
            /** Supplier */
            supplier: string;
        };
        /** PackingRules */
        PackingRules: {
            /** Boxes */
            boxes?: components["schemas"]["BoxRule"][];
            duration_limit?: components["schemas"]["DurationLimit"];
            /** Products */
            products?: {
                [key: string]: components["schemas"]["ProductRule"];
            };
        };
        /** PackingRules */
        "PackingRules-Input": {
            /** Boxes */
            boxes?: components["schemas"]["BoxRule"][];
            duration_limit?: components["schemas"]["DurationLimit-Input"];
            /** Products */
            products?: {
                [key: string]: components["schemas"]["ProductRule"];
            };
        };
        /** PackingRules */
        "PackingRules-Output": {
            /** Boxes */
            boxes?: components["schemas"]["BoxRule"][];
            duration_limit?: components["schemas"]["DurationLimit-Output"];
            /** Products */
            products?: {
                [key: string]: components["schemas"]["ProductRule"];
            };
        };
        /** PlanSelection */
        PlanSelection: {
            /** Positions */
            positions: number[];
            /** Version */
            version: number;
        };
        /** Preferences */
        Preferences: {
            /** Hidden Order Columns */
            hidden_order_columns?: string[];
        };
        /** PreferencesResponse */
        PreferencesResponse: {
            preferences: components["schemas"]["Preferences"];
        };
        /** ProductRule */
        ProductRule: {
            /**
             * Max Above G
             * @default null
             */
            max_above_g: number | null;
            /**
             * Max Layers
             * @default null
             */
            max_layers: number | null;
            /**
             * Rotations
             * @default [
             *       "XYZ",
             *       "YXZ",
             *       "XZY",
             *       "ZXY"
             *     ]
             */
            rotations: ("XYZ" | "YXZ" | "XZY" | "ZXY" | "YZX" | "ZYX")[];
            /**
             * Weight G
             * @default null
             */
            weight_g: number | null;
        };
        /** QuoteChanges */
        QuoteChanges: {
            /** Added */
            added?: {
                [key: string]: string;
            }[];
            /** Edits */
            edits?: {
                [key: string]: {
                    [key: string]: string;
                } | null;
            };
        };
        /** QuotePage */
        QuotePage: {
            /**
             * All Selected
             * @default false
             */
            all_selected: boolean;
            changes?: components["schemas"]["QuoteChanges"];
            /** Errors */
            errors?: string[];
            /** Filters */
            filters?: {
                [key: string]: string[];
            };
            /** Geo */
            geo?: {
                [key: string]: string;
            }[] | null;
            /**
             * Keep Positions
             * @default false
             */
            keep_positions: boolean;
            /**
             * Page
             * @default 0
             */
            page: number;
            /**
             * Page Size
             * @default 20
             */
            page_size: number;
            /** Revision */
            revision: string;
            /**
             * Search
             * @default
             */
            search: string;
            sort?: components["schemas"]["Sort"] | null;
            /**
             * State
             * @default
             */
            state: string;
            /**
             * Supplier
             * @default
             */
            supplier: string;
            /**
             * Zone
             * @default
             */
            zone: string;
        };
        /** Reservation */
        Reservation: {
            /** Box */
            box: string;
            /** Count */
            count: number;
            /** Supplier */
            supplier: string;
        };
        /** ReviewLine */
        ReviewLine: {
            /**
             * Arrival Time
             * @default
             */
            arrival_time: string;
            /** Center Id */
            center_id: string;
            /** Center Sap */
            center_sap: string;
            /** Drug Sap */
            drug_sap: string;
            /**
             * Hospital Address
             * @default
             */
            hospital_address: string;
            /** Hospital City */
            hospital_city: string;
            /** Plan Id */
            plan_id: string;
            /** Unit */
            unit: string;
            /** Zone Raw */
            zone_raw: string;
        };
        /** SegmentAdjustment */
        SegmentAdjustment: {
            /**
             * Box Count
             * @default null
             */
            box_count: number | null;
            /**
             * Box Id
             * @default null
             */
            box_id: string | null;
            /**
             * Reset Price
             * @default false
             */
            reset_price: boolean;
            /** Unit Id */
            unit_id: string;
            /**
             * Unit Price
             * @default null
             */
            unit_price: string | null;
        };
        /** SegmentResult */
        SegmentResult: {
            /**
             * Amount
             * @default null
             */
            amount: string | null;
            /**
             * Box Count
             * @default 0
             */
            box_count: number;
            /**
             * Box Id
             * @default null
             */
            box_id: string | null;
            /** Box Options */
            box_options?: components["schemas"]["BoxOption"][];
            /** Box Parts */
            box_parts?: components["schemas"]["BoxPart"][];
            /** @default null */
            capacity_source: components["schemas"]["StatusSource"] | null;
            /**
             * Editable
             * @default false
             */
            editable: boolean;
            /**
             * Manual Changes
             * @description 人工修改的字段及该承运商首次推荐值，单价按当前箱型合同价对比
             */
            manual_changes?: {
                [key: string]: string;
            };
            /**
             * Manual Price
             * @default false
             */
            manual_price: boolean;
            /** Max Box Count */
            max_box_count: number;
            /**
             * Minimum Cost Confirmed
             * @default null
             */
            minimum_cost_confirmed: boolean | null;
            /**
             * Note
             * @default null
             */
            note: string | null;
            /** @default null */
            packing_failure: components["schemas"]["PackingFailure"] | null;
            /**
             * Peak Box Utilization
             * @default null
             */
            peak_box_utilization: number | null;
            /**
             * Termination
             * @default null
             */
            termination: string | null;
            /** Unit Id */
            unit_id: string;
            /**
             * Unit Price
             * @default null
             */
            unit_price: string | null;
            /**
             * Volume Utilization
             * @default null
             */
            volume_utilization: string | null;
            /**
             * Zone Id
             * @default null
             */
            zone_id: string | null;
            /**
             * Zone Label
             * @default
             */
            zone_label: string;
        };
        /**
         * SelectionSource
         * @enum {string}
         */
        SelectionSource: "recommended_auto" | "manual";
        /** SessionResponse */
        SessionResponse: {
            /** Token */
            token: string;
        };
        /** ShipmentSelection */
        ShipmentSelection: {
            /** Draft Id */
            draft_id?: string | null;
            /** Revisions */
            revisions: {
                [key: string]: number;
            };
            /**
             * Selection Version
             * @default 0
             */
            selection_version: number;
        };
        /** ShipmentSummary */
        ShipmentSummary: {
            /**
             * Batch Number
             * @default
             */
            batch_number: string;
            /** Boxes */
            boxes: components["schemas"]["Reservation"][];
            /** Carriers */
            carriers?: components["schemas"]["CarrierSummary"][];
            /** Committed At */
            committed_at: string | null;
            cost: components["schemas"]["CostSummary"];
            /** Destination */
            destination: string;
            /**
             * Expired
             * @default false
             */
            expired: boolean;
            /**
             * Filename
             * @default
             */
            filename: string;
            /** Files */
            files?: string[];
            /** Order Ids */
            order_ids: string[];
            /** Origin */
            origin: string;
            /**
             * Remaining
             * @default 0
             */
            remaining: number;
            /** Report Id */
            report_id?: string | null;
            /** Simulation Id */
            simulation_id: string;
        };
        /** ShutdownResponse */
        ShutdownResponse: {
            /** Status */
            status: string;
        };
        /** SimulationParameters */
        SimulationParameters: {
            /**
             * Alpha
             * @default 0.80
             */
            alpha: number | string;
            /**
             * Default Origin City
             * @default 苏州
             */
            default_origin_city: string;
            /**
             * Mode
             * @default enforce_3d
             * @enum {string}
             */
            mode: "scalar" | "preview_3d" | "shadow_3d" | "enforce_3d";
            rules?: components["schemas"]["PackingRules"];
            /**
             * Strategy
             * @default cost
             * @constant
             */
            strategy: "cost";
            /** Suppliers */
            suppliers: string[];
        };
        /** SimulationParameters */
        "SimulationParameters-Input": {
            /**
             * Alpha
             * @default 0.80
             */
            alpha: number | string;
            /**
             * Default Origin City
             * @default 苏州
             */
            default_origin_city: string;
            /**
             * Mode
             * @default enforce_3d
             * @enum {string}
             */
            mode: "scalar" | "preview_3d" | "shadow_3d" | "enforce_3d";
            rules?: components["schemas"]["PackingRules-Input"];
            /**
             * Strategy
             * @default cost
             * @constant
             */
            strategy: "cost";
            /** Suppliers */
            suppliers: string[];
        };
        /** SimulationParameters */
        "SimulationParameters-Output": {
            /**
             * Alpha
             * @default 0.80
             */
            alpha: string;
            /**
             * Default Origin City
             * @default 苏州
             */
            default_origin_city: string;
            /**
             * Mode
             * @default enforce_3d
             * @enum {string}
             */
            mode: "scalar" | "preview_3d" | "shadow_3d" | "enforce_3d";
            rules?: components["schemas"]["PackingRules-Output"];
            /**
             * Strategy
             * @default cost
             * @constant
             */
            strategy: "cost";
            /** Suppliers */
            suppliers: string[];
        };
        /** SimulationRequest */
        SimulationRequest: {
            parameters: components["schemas"]["SimulationParameters"];
        };
        /** SimulationResponse */
        SimulationResponse: {
            /**
             * Batch Number
             * @default
             */
            batch_number: string;
            /**
             * Committed
             * @default false
             */
            committed: boolean;
            /**
             * Committed At
             * @default null
             */
            committed_at: string | null;
            cost_summary: components["schemas"]["CostSummary"];
            /** Created At */
            created_at: string;
            /** Default Positions */
            default_positions?: number[];
            /**
             * Expired
             * @default false
             */
            expired: boolean;
            /**
             * Filename
             * @default
             */
            filename: string;
            /** Files */
            files?: string[];
            /** Orders */
            orders: components["schemas"]["OrderResult"][];
            parameters: components["schemas"]["SimulationParameters"];
            /** Pending Orders */
            pending_orders?: {
                [key: string]: string[];
            };
            /**
             * Plan Number
             * @default null
             */
            plan_number: string | null;
            /**
             * Positions
             * @default null
             */
            positions: number[] | null;
            /**
             * Selection Version
             * @default 0
             */
            selection_version: number;
            /**
             * Shipment Ids
             * @default null
             */
            shipment_ids: string[] | null;
            /** Simulation Id */
            simulation_id: string;
        };
        /** Sort */
        Sort: {
            /**
             * Direction
             * @enum {string}
             */
            direction: "ascend" | "descend";
            /** Key */
            key: string;
        };
        /**
         * StatusKind
         * @enum {string}
         */
        StatusKind: "ok" | "warn" | "bad" | "blue" | "default";
        /**
         * StatusSource
         * @enum {string}
         */
        StatusSource: "matrix" | "geometry";
        /** SupplierProposal */
        SupplierProposal: {
            /**
             * Complete
             * @default false
             */
            complete: boolean;
            /**
             * Packing Status
             * @default null
             */
            packing_status: string | null;
            /** Reasons */
            reasons?: string[];
            /** Segments */
            segments: components["schemas"]["SegmentResult"][];
            /** Supplier Id */
            supplier_id: string;
            /**
             * Supplier Name
             * @default
             */
            supplier_name: string;
            /**
             * Total Amount
             * @default null
             */
            total_amount: string | null;
            /**
             * Under Constraint
             * @default true
             */
            under_constraint: boolean;
        };
        /** Task */
        Task: {
            /** Actions */
            actions: string[];
            /** Amount */
            amount: string | null;
            /** Can Edit */
            can_edit: boolean;
            /** Confirmed At */
            confirmed_at: string | null;
            /** Created */
            created: string;
            /** Deferred Count */
            deferred_count?: number | null;
            /** Expires At */
            expires_at?: number | null;
            /** Filename */
            filename: string;
            /** Files */
            files: string[];
            /** Id */
            id: string;
            /** Included Count */
            included_count?: number | null;
            /** Job Id */
            job_id: string | null;
            /** Message */
            message: string | null;
            /** Number */
            number: string;
            /** Origin */
            origin: string;
            /** Purge At */
            purge_at: number | null;
            /** Reminder */
            reminder: boolean;
            /** Revision */
            revision: number;
            /** Sheet */
            sheet: string;
            /** Shipped */
            shipped: number | null;
            /** Status */
            status: string;
            /** Suppliers */
            suppliers: string[];
        };
        /** ValidationBlocker */
        ValidationBlocker: {
            /** Code */
            code: string;
            /** Message */
            message: string;
            /**
             * Order Id
             * @default null
             */
            order_id: string | null;
        };
        /** ValidationError */
        ValidationError: {
            /** Context */
            ctx?: Record<string, never>;
            /** Input */
            input?: unknown;
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
        };
        /** ValidationResult */
        ValidationResult: {
            /** Blockers */
            blockers: components["schemas"]["ValidationBlocker"][];
            /** Expired */
            expired: boolean;
            /** Valid */
            valid: boolean;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    batches_api_v1_batches_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Task"][];
                };
            };
        };
    };
    task_api_v1_batches__batch__get: {
        parameters: {
            query?: {
                result?: string | null;
            };
            header?: never;
            path: {
                batch: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Task"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    editor_api_v1_batches__batch__editor__action__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                batch: string;
                action: "claim" | "renew" | "release" | "takeover";
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": boolean;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    version_api_v1_batches__batch__revisions__revision__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                batch: string;
                revision: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    change_task_api_v1_batches__batch___action__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                batch: string;
                action: "abandon" | "restore" | "purge";
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: boolean;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    jobs_api_v1_calculation_jobs_get: {
        parameters: {
            query?: {
                batch?: string | null;
                ended?: boolean;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"][];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    submit_api_v1_calculation_jobs_post: {
        parameters: {
            query?: never;
            header: {
                "Idempotency-Key": string;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SimulationRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    status_api_v1_calculation_jobs__jid__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                jid: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cancel_api_v1_calculation_jobs__jid__cancel_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                jid: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    resume_api_v1_calculation_jobs__jid__resume_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                jid: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_datasets_api_v1_datasets_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DatasetStatusResponse"];
                };
            };
        };
    };
    review_draft_api_v1_datasets_review_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Body_review_draft_api_v1_datasets_review_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OrderIssue"][];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_review_api_v1_datasets_review_export_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Body_export_review_api_v1_datasets_review_export_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": string;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    suppliers_api_v1_datasets_suppliers_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": string[];
                };
            };
        };
    };
    temperatures_api_v1_datasets_temperatures_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": string[];
                };
            };
        };
    };
    update_temperatures_api_v1_datasets_temperatures_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Body_update_temperatures_api_v1_datasets_temperatures_put"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": string[];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    validate_api_v1_datasets_validate_post: {
        parameters: {
            query?: {
                origin?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": string[];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    clear_dataset_api_v1_datasets__kind__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: components["schemas"]["DatasetKind"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_master_api_v1_datasets__kind__export_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: components["schemas"]["DatasetKind"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    import_dataset_api_v1_datasets__kind__import_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: components["schemas"]["DatasetKind"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_import_dataset_api_v1_datasets__kind__import_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    preview_dataset_api_v1_datasets__kind__preview_get: {
        parameters: {
            query?: {
                offset?: number;
            };
            header?: never;
            path: {
                kind: components["schemas"]["DatasetKind"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DatasetPreview"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    add_row_api_v1_datasets__kind__rows_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: components["schemas"]["DatasetKind"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Body_add_row_api_v1_datasets__kind__rows_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_row_api_v1_datasets__kind__rows__index__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: components["schemas"]["DatasetKind"];
                index: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Body_delete_row_api_v1_datasets__kind__rows__index__delete"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    edit_row_api_v1_datasets__kind__rows__index__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: components["schemas"]["DatasetKind"];
                index: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Body_edit_row_api_v1_datasets__kind__rows__index__patch"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    master_content_api_v1_drafts_master_content_get: {
        parameters: {
            query: {
                revision: number;
                conflict?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    master_index_api_v1_drafts_master_index_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    }[];
                };
            };
        };
    };
    drafts_api_v1_drafts__kind__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: "orders" | "master";
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    }[];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    save_draft_api_v1_drafts__kind__put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: "orders" | "master";
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Draft"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    status_api_v1_governance_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    history_api_v1_governance_master__kind__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: "pv" | "geo" | "quotes" | "cap" | "zones" | "settings";
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    publish_api_v1_governance_master__kind___step__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: "pv" | "geo" | "quotes" | "cap" | "zones" | "settings";
                step: "preview" | "publish";
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Change"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    change_plan_api_v1_governance_plans__sid___action__post: {
        parameters: {
            query?: {
                discard_stale_drafts?: boolean;
            };
            header?: never;
            path: {
                sid: string;
                action: "end" | "reopen" | "purge";
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: boolean;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    health_api_v1_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthResponse"];
                };
            };
        };
    };
    master_center_api_v1_master_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    save_center_api_v1_master_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Body_save_center_api_v1_master_put"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    preview_duration_api_v1_master_duration_impact_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Body_preview_duration_api_v1_master_duration_impact_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    master_logs_api_v1_master_logs_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    quote_page_api_v1_master_page_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QuotePage"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    preview_center_api_v1_master__tab__preview_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                tab: "quotes" | "geo" | "pv";
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_preview_center_api_v1_master__tab__preview_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: string;
                    }[];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    center_template_api_v1_master__tab__template_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                tab: "quotes" | "geo" | "pv";
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_orders_api_v1_orders_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OrderListResponse"];
                };
            };
        };
    };
    update_orders_api_v1_orders_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["OrderRowsUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OrderListResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    set_dimensions_api_v1_orders_dimensions_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DimensionUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OrderListResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    import_orders_api_v1_orders_import_post: {
        parameters: {
            query?: {
                sheet?: string | null;
                origin?: string;
                supplier?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_import_orders_api_v1_orders_import_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OrderImportResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    load_sample_orders_api_v1_orders_sample_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OrderImportResult"];
                };
            };
        };
    };
    exit_sample_api_v1_orders_sample_delete: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OrderListResponse"];
                };
            };
        };
    };
    order_template_api_v1_orders_template_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    job_status_api_v1_packing_jobs__job_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PackingJobStatus"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cancel_job_api_v1_packing_jobs__job_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    job_plans_api_v1_packing_jobs__job_id__plans_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PackingPlanSummary"][];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    job_bin_api_v1_packing_jobs__job_id__plans__plan_id__bins__bin_id__get: {
        parameters: {
            query?: {
                stage?: number;
            };
            header?: never;
            path: {
                job_id: string;
                plan_id: string;
                bin_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PackingBinDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    job_original_api_v1_packing_jobs__job_id__plans__plan_id__original_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
                plan_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PackingBinDetail"][];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_preferences_api_v1_preferences_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PreferencesResponse"];
                };
            };
        };
    };
    put_preferences_api_v1_preferences_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Preferences"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PreferencesResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    recent_reports_api_v1_reports_get: {
        parameters: {
            query?: {
                before?: number | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ShipmentSummary"][];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    download_report_api_v1_reports__simulation_id___kind__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                simulation_id: string;
                kind: components["schemas"]["ExportKind"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_session_api_v1_session_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SessionResponse"];
                };
            };
        };
    };
    login_api_v1_session_login_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Login"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    logout_api_v1_session_logout_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
        };
    };
    register_api_v1_session_register_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Credentials"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    shutdown_api_v1_shutdown_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ShutdownResponse"];
                };
            };
        };
    };
    create_simulation_api_v1_simulations_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SimulationRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SimulationResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_simulation_api_v1_simulations__simulation_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                simulation_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SimulationResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    commit_simulation_api_v1_simulations__simulation_id__commit_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                simulation_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CommitResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_simulation_api_v1_simulations__simulation_id__exports__kind__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                simulation_id: string;
                kind: components["schemas"]["ExportKind"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    save_adjustment_api_v1_simulations__simulation_id__orders__order_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                simulation_id: string;
                order_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AdjustmentRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AdjustmentResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    discard_adjustment_api_v1_simulations__simulation_id__orders__order_id__discard_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                simulation_id: string;
                order_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DiscardRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AdjustmentResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    start_job_api_v1_simulations__simulation_id__orders__order_id__packing_jobs_post: {
        parameters: {
            query: {
                revision: number;
                deep?: boolean;
                draft_id?: string | null;
            };
            header?: never;
            path: {
                simulation_id: string;
                order_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PackingJobCreated"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    preview_adjustment_api_v1_simulations__simulation_id__orders__order_id__preview_post: {
        parameters: {
            query?: {
                persist?: boolean;
            };
            header?: never;
            path: {
                simulation_id: string;
                order_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AdjustmentRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AdjustmentResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    recalculate_api_v1_simulations__simulation_id__orders__order_id__recalculate_post: {
        parameters: {
            query: {
                revision: number;
                confirm_reset?: boolean;
                draft_id?: string | null;
            };
            header?: never;
            path: {
                simulation_id: string;
                order_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AdjustmentResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    choose_tickets_api_v1_simulations__simulation_id__selection_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                simulation_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PlanSelection"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: number;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    shipment_summary_api_v1_simulations__simulation_id__shipment_post: {
        parameters: {
            query?: {
                confirm?: boolean;
            };
            header?: {
                "Idempotency-Key"?: string;
            };
            path: {
                simulation_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ShipmentSelection"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ShipmentSummary"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    validate_simulation_api_v1_simulations__simulation_id__validation_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                simulation_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ValidationResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    download_template_api_v1_templates__kind__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: components["schemas"]["DatasetKind"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
