from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json

from tests.fixtures_local import SAMPLE, CatalogCase
from quay_fittings.server import Credentials, make_server


class TestLiveWorkflow(CatalogCase):
    def setUp(self):
        super().setUp()
        authority = Credentials('runtime-proof-key', ())
        self.http = make_server(self.portal, credentials=authority)
        thread = Thread(target=self.http.serve_forever, kwargs={'poll_interval':.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.origin = f'http://127.0.0.1:{self.http.server_port}'

    def call(self, path, data=None, credential=None):
        headers = {'Content-Type': 'application/json'} if data is not None else {}
        if credential:
            headers['Authorization'] = 'Bearer ' + credential
        gear_payload = None if data is None else json.dumps(data).encode()
        request = Request(self.origin + path, data=gear_payload, headers=headers)
        try:
            gear_result = urlopen(request, timeout=3)
        except HTTPError as error:
            gear_result = error
        with gear_result:
            return gear_result.status, json.load(gear_result)

    def test_route_catalog_matches_dispatcher(self):
        status, inventory = self.call('/routes')
        self.assertEqual(status, 200)
        self.assertIn('/api/fittings/lookup', inventory['routes']['POST'])
        self.assertEqual(self.call('/healthz')[1]['release'], 1)

    def test_publications_require_authorization(self):
        update = self.sample['incident']
        status, denied = self.call('/api/releases', update)
        self.assertEqual((status, denied['error']), (403, 'operator-required'))
        status, gear_published_at = self.call('/api/releases', update, 'runtime-proof-key')
        self.assertEqual((status, gear_published_at['revision']), (200, 2))

    def test_live_workflow_uses_new_versions_and_recovers(self):
        normal = self.call('/api/fittings/lookup', self.gear_request_body())[1]
        self.portal.gear_registry.publish(self.sample['incident'])
        stale = self.call('/api/fittings/lookup', self.gear_request_body())[1]
        rollback = {'base': 2, 'to': 1, 'operation_id': 'restore-feed'}
        self.assertEqual(200, self.call('/api/rollbacks', rollback, 'runtime-proof-key')[0])
        restored = self.call('/api/fittings/lookup', self.gear_request_body())[1]
        self.assertEqual([normal['state'], stale['state'], restored['state']],
                         [self.sample['expected'][key] for key in ('normal','degraded','recovered')])
        self.assertEqual([1,2,3], [receipt['release'] for receipt in (normal, stale, restored)])

    def test_malformed_json_and_unknown_auth_have_structured_errors(self):
        status, rejected = self.call('/api/fittings/lookup', self.gear_request_body(), 'incorrect')
        self.assertEqual((status, rejected['error']), (401, 'invalid-token'))
        connection = HTTPConnection('127.0.0.1', self.http.server_port, timeout=3)
        self.addCleanup(connection.close)
        connection.request('POST', '/api/fittings/lookup', body=b'{"at": 1, "at": 2}', headers={'Content-Type': 'application/json'})
        report = connection.getresponse()
        self.assertEqual(report.status, 400)
        self.assertEqual(json.load(report)['error'], 'duplicate-field')
        connection.request('POST', '/api/fittings/lookup', body=b'{"at": 1e309}', headers={'Content-Type': 'application/json'})
        overflow = connection.getresponse()
        self.assertEqual(overflow.status, 400)
        self.assertEqual(json.load(overflow)['error'], 'invalid-number')

    def test_concurrent_search_retries_share_one_persisted_receipt(self):
        gear_payload = self.gear_request_body(request_id='concurrent-request')
        with ThreadPoolExecutor(max_workers=3) as workers:
            replies = list(workers.map(lambda _: self.call('/api/fittings/lookup', gear_payload), range(3)))
        self.assertEqual([status for status, _ in replies], [200,200,200])
        self.assertEqual(replies[0][1], replies[1][1])
        self.assertEqual(replies[0][1], replies[2][1])

    def test_dictionary_publication_switches_live_queries_only(self):
        legacy = self.perform()
        gear_entry = self.request['query']
        updated = self.amend_gear(gear_rules={'lift_envelope_aliases': {gear_entry: 'zebra-test-obsolete'}})
        after = self.perform(gear_query_value=gear_entry)
        self.assertEqual(after['release'], updated['revision'])
        self.assertFalse(after['items'])
        historical = self.perform(gear_edition_id=1)
        self.assertEqual([item['terminal_yard'] for item in legacy['items']], [item['terminal_yard'] for item in historical['items']])

    def test_lexicon_rollout_flow_over_http(self):
        status, inventory = self.call('/routes')
        self.assertEqual(status, 200)
        for path in ('/api/lexicon/rehearsals', '/api/lexicon/commits', '/api/lexicon/cancellations'):
            self.assertIn(path, inventory['routes']['POST'])
        lexicon_batch = json.loads((SAMPLE.parent / 'lexicon_batch.json').read_text(encoding='utf-8'))
        status, denied = self.call('/api/lexicon/rehearsals', lexicon_batch)
        self.assertEqual((status, denied['error']), (403, 'operator-required'))
        status, ruling = self.call('/api/lexicon/rehearsals', lexicon_batch, 'runtime-proof-key')
        self.assertEqual(status, 200)
        self.assertEqual((ruling['adopt'], sorted(ruling['hold'])), (['east'], ['west']))
        live = self.call('/api/fittings/lookup', self.gear_request_body(gear_query_value='quarter lock'))[1]
        self.assertEqual((live['release'], live['rewrites']), (1, []))
        launch = {'ruling': ruling['ruling'], 'operation_id': 'launch-quarter-lock'}
        status, report = self.call('/api/lexicon/commits', launch, 'runtime-proof-key')
        self.assertEqual((status, report['revision']), (200, 2))
        handover = {'query': 'quarter lock', 'at': self.gear_as_of, 'options': {'minimum': 24}}
        status, flagged = self.call('/api/fittings/lookup', handover)
        self.assertEqual((status, flagged['error']), (422, 'ambiguous-alias'))
        scoped = self.call('/api/fittings/lookup', handover | {'options': {'minimum': 24, 'quay': 'east'}})[1]
        self.assertEqual(scoped['items'][0]['terminal_yard'], 'qx-e25')
        status, _ = self.call('/api/lexicon/cancellations', {'ruling': ruling['ruling'], 'operation_id': 'stop-1'}, 'runtime-proof-key')
        self.assertEqual(status, 409)
