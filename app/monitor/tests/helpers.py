from unittest import mock

from monitor import prometheus


class FakePrometheus:
    """Trả lời thay Prometheus. rows: {đoạn có trong truy vấn: [(nhãn, giá trị)]}."""

    def __init__(self, test):
        self.rows, self.names = {}, []
        self.asked, self.is_down = [], False
        patch = mock.patch.object(prometheus, "_get", self.answer)
        patch.start()
        test.addCleanup(patch.stop)

    def answer(self, path, **params):
        if self.is_down:
            raise prometheus.PrometheusDown("URLError")
        if path == "series":
            return self.names
        text = params["query"]
        self.asked.append(text)
        rows = [row for part, found in self.rows.items() if part in text for row in found]
        if path == "query":
            return [
                {"metric": {k: str(v) for k, v in labels.items()}, "value": [0, str(value)]}
                for labels, value in rows
            ]
        return [
            {"metric": labels, "values": [[at, str(value)] for at, value in values]}
            for labels, values in rows
            if isinstance(values, list)
        ]
