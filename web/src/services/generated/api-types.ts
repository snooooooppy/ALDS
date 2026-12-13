export interface paths {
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
            /** Expected Revision */
            expected_revision: number;
            /**
             * Reason
             * @default
             */
            reason: string;
            /** Segments */
            segments: components["schemas"]["SegmentAdjustment"][];
        };
        /** AdjustmentResult */
        AdjustmentResult: {
            /** Changed */
            changed: boolean;
            order: components["schemas"]["OrderResult"];
            /** Revision */
            revision: number;
        };
        /** Body_import_dataset_api_v1_datasets__kind__import_post */
        Body_import_dataset_api_v1_datasets__kind__import_post: {
            /** Files */
            files: string[];
        };
        /** CostSummary */
        CostSummary: {
            /** Best */
            best: string;
            /** Blocked */
            blocked: number;
            /** Comparable */
            comparable: boolean;
            /** Covered */
            covered: number;
            /** Current */
            current: string;
            /** Gap */
            gap: string;
            /** Incomplete Selected */
            incomplete_selected: number;
            /**
             * Manual Released
             * @default 0
             */
            manual_released: number;
            /** No Plan */
            no_plan: number;
            /** Orders */
            orders?: components["schemas"]["OrderCost"][];
            /** Total */
            total: number;
            /** Worst */
            worst: string;
        };
        /**
         * DatasetKind
         * @enum {string}
         */
        DatasetKind: "quotes" | "geo" | "pv" | "cap" | "zones" | "region" | "allowed_boxes" | "volume_map" | "packing";
        /** DatasetPreview */
        DatasetPreview: {
            /** Columns */
            columns: string[];
            kind: components["schemas"]["DatasetKind"];
            /** Rows */
            rows: string[][];
            /** Total */
            total: number;
        };
        /** DatasetStatus */
        DatasetStatus: {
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
        };
        /** DatasetStatusResponse */
        DatasetStatusResponse: {
            /** Datasets */
            datasets: components["schemas"]["DatasetStatus"][];
            /** Missing */
            missing?: components["schemas"]["DatasetKind"][];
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
        ExportKind: "simulation" | "appointment";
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
            /** Imported */
            imported: number;
            kind: components["schemas"]["DatasetKind"];
            /** Replaced */
            replaced: boolean;
            /** Warnings */
            warnings?: string[];
        };
        /** OrderCost */
        OrderCost: {
            /**
             * Best
             * @default null
             */
            best: string | null;
            /**
             * Capped
             * @default false
             */
            capped: boolean;
            /**
             * Current
             * @default null
             */
            current: string | null;
            /**
             * Included
             * @default false
             */
            included: boolean;
            /**
             * Manual
             * @default false
             */
            manual: boolean;
            /**
             * N Complete
             * @default 0
             */
            n_complete: number;
            /** Order Id */
            order_id: string;
            /**
             * Reason
             * @default
             */
            reason: string;
            /**
             * Selected Complete
             * @default false
             */
            selected_complete: boolean;
            /**
             * Worst
             * @default null
             */
            worst: string | null;
        };
        /** OrderImportRequest */
        OrderImportRequest: {
            /** Rows */
            rows: components["schemas"]["OrderRow"][];
        };
        /** OrderImportResult */
        OrderImportResult: {
            /** Imported */
            imported: number;
            /** Orders */
            orders: components["schemas"]["OrderRow"][];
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
             * Current Amount
             * @default null
             */
            current_amount: string | null;
            /** Order Id */
            order_id: string;
            /** Proposals */
            proposals?: components["schemas"]["SupplierProposal"][];
            /**
             * Selected Supplier Id
             * @default null
             */
            selected_supplier_id: string | null;
            /** @default recommended_auto */
            selection_source: components["schemas"]["SelectionSource"];
            status: components["schemas"]["OrderStatus"];
        };
        /**
         * OrderRow
         * @description 35 列订单行。数量必须为正整数，禁止静默截断。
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
        /** Preferences */
        Preferences: {
            /** Hidden Order Columns */
            hidden_order_columns?: string[];
        };
        /** PreferencesResponse */
        PreferencesResponse: {
            preferences: components["schemas"]["Preferences"];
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
            /** @default null */
            capacity_source: components["schemas"]["StatusSource"] | null;
            /**
             * Note
             * @default null
             */
            note: string | null;
            /** Unit Id */
            unit_id: string;
            /**
             * Unit Price
             * @default null
             */
            unit_price: string | null;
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
            /** Suppliers */
            suppliers: string[];
        };
        /** SimulationRequest */
        SimulationRequest: {
            parameters: components["schemas"]["SimulationParameters"];
        };
        /** SimulationResponse */
        SimulationResponse: {
            cost_summary: components["schemas"]["CostSummary"];
            /** Created At */
            created_at: string;
            /** Orders */
            orders?: components["schemas"]["OrderResult"][];
            parameters: components["schemas"]["SimulationParameters"];
            /** Simulation Id */
            simulation_id: string;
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
            /** Reasons */
            reasons?: string[];
            /** Segments */
            segments?: components["schemas"]["SegmentResult"][];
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
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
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
