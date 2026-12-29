"""Platform registry — defines supported platforms, their default mode,
credential fields, and fetch logic.

Aligned with Rust 2.x v2.5.1 (10 families, 23 selectable entries plus
`command_code_goat` kept as a hidden compatibility alias).
"""
from dataclasses import dataclass, field


PRIMARY_WINDOW_ORDER = ("total", "monthly", "monthly_code", "weekly", "5h")


@dataclass
class PlatformMeta:
    key: str                   # internal id, e.g. "deepseek"
    display_name: str          # shown in UI, e.g. "DeepSeek"
    default_mode: str          # "payg" or "package"
    supports_payg: bool = True
    supports_package: bool = True
    cred_fields: list = field(default_factory=list)
    console_url: str = ""
    # Package-specific: which windows to display
    package_windows: list = field(default_factory=lambda: ["5h", "weekly", "monthly"])
    default_billing_period: str | None = None
    window_pools: dict | None = None
    precise_windows: bool = False
    has_status_page: bool = False
    # Kept for old configs only; hidden from new-account platform pickers.
    hidden_in_picker: bool = False

    def primary_window(self) -> str | None:
        """Primary quota window matching Rust `PlatformMeta::primary_window`."""
        for win in PRIMARY_WINDOW_ORDER:
            if win in self.package_windows:
                return win
        return self.package_windows[0] if self.package_windows else None


PLATFORMS = {
    "deepseek": PlatformMeta(
        key="deepseek",
        display_name="DeepSeek",
        default_mode="payg",
        supports_payg=True,
        supports_package=False,
        console_url="https://platform.deepseek.com",
        has_status_page=True,
    ),
    "opencode_go": PlatformMeta(
        key="opencode_go",
        display_name="OpenCode Go",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        console_url="https://opencode.ai/auth",
        package_windows=["5h", "weekly", "monthly"],
        precise_windows=True,
        has_status_page=False,
    ),
    "command_code": PlatformMeta(
        key="command_code",
        display_name="Command Code",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        console_url="https://commandcode.ai",
        package_windows=["5h", "weekly", "monthly"],
        default_billing_period="monthly",
        precise_windows=True,
        has_status_page=False,
    ),
    # Legacy alias kept so older configs transparently route to the 4-step client.
    "command_code_goat": PlatformMeta(
        key="command_code_goat",
        display_name="Command Code GOAT",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        console_url="https://commandcode.ai",
        package_windows=["5h", "weekly", "monthly"],
        default_billing_period="monthly",
        precise_windows=True,
        has_status_page=False,
        hidden_in_picker=True,
    ),
    "codearts": PlatformMeta(
        key="codearts",
        display_name="Huawei CodeArts",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        console_url="https://codearts.huaweicloud.com",
        package_windows=["total", "basic", "on_demand", "bonus"],
        default_billing_period="total",
        precise_windows=True,
        has_status_page=False,
    ),
    "glm_coding_cn": PlatformMeta(
        key="glm_coding_cn",
        display_name="GLM Coding Plan (CN)",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        console_url="https://open.bigmodel.cn",
        package_windows=["5h", "weekly", "monthly"],
        default_billing_period="weekly",
        has_status_page=False,
    ),
    "glm_coding_global": PlatformMeta(
        key="glm_coding_global",
        display_name="GLM Coding Plan (Global)",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        console_url="https://z.ai",
        package_windows=["5h", "weekly", "monthly"],
        default_billing_period="weekly",
        has_status_page=False,
    ),
    "glm_payg_cn": PlatformMeta(
        key="glm_payg_cn",
        display_name="GLM Balance (CN)",
        default_mode="payg",
        supports_payg=True,
        supports_package=False,
        package_windows=[],
        console_url="https://open.bigmodel.cn",
        has_status_page=False,
    ),
    "glm_payg_global": PlatformMeta(
        key="glm_payg_global",
        display_name="GLM Balance (Global)",
        default_mode="payg",
        supports_payg=True,
        supports_package=False,
        package_windows=[],
        console_url="https://z.ai",
        has_status_page=False,
    ),
    "kimi_token_cn": PlatformMeta(
        key="kimi_token_cn",
        display_name="Kimi (CN)",
        default_mode="payg",
        supports_payg=True,
        supports_package=False,
        package_windows=[],
        has_status_page=False,
        console_url="https://platform.moonshot.cn",
    ),
    "kimi_token_global": PlatformMeta(
        key="kimi_token_global",
        display_name="Kimi (Global)",
        default_mode="payg",
        supports_payg=True,
        supports_package=False,
        package_windows=[],
        has_status_page=False,
        console_url="https://platform.moonshot.ai",
    ),
    "kimi_coding_cn": PlatformMeta(
        key="kimi_coding_cn",
        display_name="Kimi For Coding (CN)",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        package_windows=["5h", "weekly", "monthly", "monthly_code"],
        default_billing_period="monthly",
        console_url="https://www.kimi.com/code/console",
        has_status_page=False,
    ),
    "kimi_coding_global": PlatformMeta(
        key="kimi_coding_global",
        display_name="Kimi For Coding (Global)",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        package_windows=["5h", "weekly", "monthly", "monthly_code"],
        default_billing_period="monthly",
        console_url="https://www.kimi.ai/code/console",
        has_status_page=False,
    ),
    "minimax_token_cn": PlatformMeta(
        key="minimax_token_cn",
        display_name="MiniMax Token Plan (CN)",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        console_url="https://platform.minimaxi.com",
        package_windows=["5h", "weekly"],
        has_status_page=True,
    ),
    "minimax_token_global": PlatformMeta(
        key="minimax_token_global",
        display_name="MiniMax Token Plan (Global)",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        console_url="https://platform.minimax.io",
        package_windows=["5h", "weekly"],
        has_status_page=True,
    ),
    "minimax_coding_cn": PlatformMeta(
        key="minimax_coding_cn",
        display_name="MiniMax Coding Plan (CN)",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        console_url="https://platform.minimaxi.com",
        package_windows=["5h", "weekly"],
        has_status_page=True,
    ),
    "minimax_coding_global": PlatformMeta(
        key="minimax_coding_global",
        display_name="MiniMax Coding Plan (Global)",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        console_url="https://platform.minimax.io",
        package_windows=["5h", "weekly"],
        has_status_page=True,
    ),
    "stepfun_token_cn": PlatformMeta(
        key="stepfun_token_cn",
        display_name="StepFun (CN)",
        default_mode="payg",
        supports_payg=True,
        supports_package=False,
        package_windows=[],
        console_url="https://platform.stepfun.com",
        has_status_page=False,
    ),
    "stepfun_token_global": PlatformMeta(
        key="stepfun_token_global",
        display_name="StepFun (Global)",
        default_mode="payg",
        supports_payg=True,
        supports_package=False,
        package_windows=[],
        console_url="https://platform.stepfun.ai",
        has_status_page=False,
    ),
    "stepfun_plan_cn": PlatformMeta(
        key="stepfun_plan_cn",
        display_name="StepFun Step Plan (CN)",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        package_windows=["5h", "weekly", "total"],
        default_billing_period="total",
        precise_windows=True,
        console_url="https://platform.stepfun.com",
        has_status_page=False,
    ),
    "stepfun_plan_global": PlatformMeta(
        key="stepfun_plan_global",
        display_name="StepFun Step Plan (Global)",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        package_windows=["5h", "weekly", "total"],
        default_billing_period="total",
        precise_windows=True,
        console_url="https://platform.stepfun.ai",
        has_status_page=False,
    ),
    "mimo": PlatformMeta(
        key="mimo",
        display_name="Xiaomi MiMo",
        default_mode="payg",
        supports_payg=True,
        supports_package=False,
        package_windows=[],
        console_url="https://platform.xiaomimimo.com/#/console/api-keys",
        has_status_page=False,
    ),
    "mimo_token_plan": PlatformMeta(
        key="mimo_token_plan",
        display_name="Xiaomi MiMo Token Plan",
        default_mode="package",
        supports_payg=False,
        supports_package=True,
        package_windows=["total"],
        default_billing_period="total",
        precise_windows=True,
        console_url="https://platform.xiaomimimo.com/#/console/plan-manage",
        has_status_page=False,
    ),
    "openrouter": PlatformMeta(
        key="openrouter",
        display_name="OpenRouter",
        default_mode="payg",
        supports_payg=True,
        supports_package=False,
        package_windows=[],
        has_status_page=False,
        console_url="https://openrouter.ai/settings/keys",
    ),
}


def default_currency(key: str) -> str:
    """Default display currency for pay-as-you-go platforms."""
    if key in ("kimi_token_global", "stepfun_token_global", "glm_payg_global", "openrouter"):
        return "USD"
    return "CNY"


def get_platform(key: str) -> PlatformMeta | None:
    return PLATFORMS.get(key)


def get_all_platforms() -> list[PlatformMeta]:
    return list(PLATFORMS.values())


def get_selectable_platforms() -> list[PlatformMeta]:
    """Platforms shown in add-account pickers (excludes hidden compatibility aliases)."""
    return [meta for meta in PLATFORMS.values() if not meta.hidden_in_picker]


def default_billing_period_for(pmeta: PlatformMeta | None) -> str:
    if pmeta is None:
        return "monthly"
    if pmeta.default_billing_period:
        return pmeta.default_billing_period
    if pmeta.package_windows:
        return pmeta.package_windows[-1]
    return "monthly"


# billing_period / window key -> package_history column
BILLING_COL_MAP = {
    "5h": "h5_percent",
    "weekly": "weekly_percent",
    "monthly": "monthly_percent",
    "monthly_code": "monthly_code_percent",
    # Credit pools share monthly_percent when stored as the primary bucket.
    "total": "monthly_percent",
    "basic": "h5_percent",
    "on_demand": "weekly_percent",
}


def billing_col(billing_period: str | None, default: str = "monthly_percent") -> str:
    return BILLING_COL_MAP.get(billing_period or "", default)


# status indicator -> display emoji (shared by tray/history/rainmeter)
STATUS_ICON = {
    "none": "🟢", "minor": "🟡", "major": "🟠",
    "critical": "🔴", "maintenance": "🔵",
}
