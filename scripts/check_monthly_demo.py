"""Extra real-browser controls, separate from the frozen denominator."""

from scripts.demo_monthly_brief import disposable, sample
from scripts.verify_monthly_brief import AsgiClient, browser


def main():
    if not __debug__:
        raise RuntimeError("run without optimization")
    for fmt in ("csv", "xlsx"):
        with disposable() as h:
            h.register(AsgiClient(h.app), "owner@example.com")
            obs = browser(h, sample(), fmt, "这两年的销售有什么经营异常？", "cancel")
            assert (
                obs["status"] == "cancelled" and obs["limited"] and not obs["visible"]
            )
            assert (
                obs["before"]
                == obs["jobs"]
                == obs["bindings"]
                == obs["tools"]
                == obs["receipts"]
                == 0
            )
            print(fmt, "cancel ok", flush=True)
        with disposable() as h:
            h.register(AsgiClient(h.app), "owner@example.com")
            obs = browser(h, sample(), fmt, "请帮我看看销售额环比")
            assert obs["visible"] == [
                "2025-11",
                "2025-12",
                "2130.00",
                "1415.00",
                "-715.00",
                "下降",
                "-33.57%",
                "USD",
            ]
            assert (
                obs["scope"] and obs["version"] and obs["reopened"] and obs["citation"]
            )
            assert (
                obs["tools"] == obs["bindings"] == obs["jobs"] == 1
                and obs["receipts"] == 2
            )
            print(fmt, "audit A ok", flush=True)


if __name__ == "__main__":
    main()
