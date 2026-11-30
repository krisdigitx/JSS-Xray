"""Compatibility entry point for retired Gmail sync jobs."""


def sync_orders(max_results=None):
    return {"status": "disabled", "message": "Gmail scanning is disabled; sync TikTok orders instead"}


if __name__ == "__main__":
    print(sync_orders())
