"""家宽报障的三项只读查询及共用命令行参数。"""
import os

from data.domain import DEFAULT_CASE, lookup_access, lookup_order, lookup_outage

# 仅注册三个只读查询，决定如何处理的 assess 不交给模型调用。
TOOLS = {
    "lookup_access": (lookup_access, "查询本次报障对应的接入资源。"),
    "lookup_outage": (lookup_outage, "查询受理时同端口活动告警及近 30 分钟报障户数。"),
    "lookup_order": (lookup_order, "查询受理时该户是否已有在途工单。"),
}


def restrict(function, allowed_case):
    """绑定坐席当前工单，供 ToolNode 和 MCP 服务端独立校验。"""
    def query(case_id: str) -> dict:
        if case_id != allowed_case:
            return {"code": 403, "message": "只允许查询当前报障"}
        return function(case_id)
    return query


def add_common_args(parser, *, with_intake=True):
    parser.add_argument("--case", default=DEFAULT_CASE, help="报障编号")
    parser.add_argument("--model", default=os.getenv("MODEL", "Pro/deepseek-ai/DeepSeek-V3"))
    parser.add_argument("--base_url", default=os.getenv("API_BASE", "https://api.siliconflow.cn/v1"))
    parser.add_argument("--api_key", default=os.getenv("API_KEY"))
    parser.add_argument("--query", default="请核查接入、同端口报障及在途单，是否需要再派人？",
                        help="给坐席助手的任务，报障编号由 --case 指定")
    if with_intake:
        parser.add_argument("--use-intake", action="store_true", help="使用实验 3 保存的本条报障抽取结果")


def read_intake(args):
    if args.use_intake:
        from structured_output_demo import load_intake
        intake = load_intake(args.case)
        print(f"[实验 3] 已载入 {args.case} 的受理记录，来源 {intake['source']}。")
        return intake
    return None
