import contextlib
import io
import os
import unittest
from unittest.mock import Mock, patch

import requests

from DataRetrieval.OverpassClient import OVERPASS_SERVERS, ROUNDS, OverpassClient, OverpassQueryError


def answer(status=200, json=None, text=""):
    response = Mock(status_code=status, text=text)
    response.json.return_value = json if json is not None else {"elements": []}
    if status >= 400:
        response.raise_for_status.side_effect = requests.exceptions.HTTPError(f"{status} Error")
    else:
        response.raise_for_status.return_value = None
    return response


class OverpassClientTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.sleep = self.enterContext(patch("time.sleep"))
        self.enterContext(patch.dict(os.environ, {}, clear=False))
        os.environ.pop("OVERPASS_URL", None)

    def post(self, *responses):
        self.calls = []

        def fake_post(url, **kwargs):
            self.calls.append(url)
            result = responses[len(self.calls) - 1]
            if isinstance(result, Exception):
                raise result
            return result

        with patch("requests.post", side_effect=fake_post):
            return OverpassClient.post("[out:json];node(1);out;", timeout=10)

    def test_the_first_server_is_used_when_it_answers(self):
        self.assertEqual(self.post(answer(json={"elements": [1]})), {"elements": [1]})
        self.assertEqual(self.calls, [OVERPASS_SERVERS[0]])
        self.sleep.assert_not_called()

    def test_overloaded_servers_are_skipped_without_waiting(self):
        result = self.post(answer(502), requests.exceptions.Timeout("timeout"), answer(json={"elements": [2]}))
        self.assertEqual(result, {"elements": [2]})
        self.assertEqual(self.calls, list(OVERPASS_SERVERS))
        self.sleep.assert_not_called()

    def test_an_error_page_instead_of_json_counts_as_failure(self):
        broken = answer()
        broken.json.side_effect = ValueError("no JSON")
        self.assertEqual(self.post(broken, answer(json={"elements": [3]})), {"elements": [3]})

    def test_rounds_over_all_servers_with_pauses_then_give_up(self):
        failures = [answer(504)] * (ROUNDS * len(OVERPASS_SERVERS))
        with self.assertRaisesRegex(RuntimeError, "all servers"):
            self.post(*failures)
        self.assertEqual(len(self.calls), ROUNDS * len(OVERPASS_SERVERS))
        self.assertEqual(self.sleep.call_count, ROUNDS - 1)

    def test_a_rejected_query_is_not_retried(self):
        with self.assertRaises(OverpassQueryError):
            self.post(answer(400, text="parse error"))
        self.assertEqual(len(self.calls), 1)

    def test_environment_variable_replaces_the_servers(self):
        os.environ["OVERPASS_URL"] = "http://localhost:12345/api/interpreter, https://example.test/api"
        self.post(answer(503), answer())
        self.assertEqual(self.calls, ["http://localhost:12345/api/interpreter", "https://example.test/api"])


if __name__ == "__main__":
    unittest.main()
