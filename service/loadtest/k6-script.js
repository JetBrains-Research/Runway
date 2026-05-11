import http from 'k6/http';
import { check } from 'k6';
import { SharedArray } from 'k6/data';

// Load snippets from JSONL file
const snippets = new SharedArray('snippets', function () {
  const data = open('./sample_snippets.json', 'r');
  return data
    .split('\n')
    .filter(line => line.trim().length > 0)
    .map(line => {
      const entry = JSON.parse(line);
      // Combine code with test assertions like the Kotlin version
      let fullSnippet = entry.code;
      if (entry.test_list && entry.test_list.length > 0) {
        fullSnippet += '\n\n# Execute tests\n';
        fullSnippet += entry.test_list.join('\n') + '\n';
      }
      return fullSnippet;
    });
});

// Get stages from environment variable or use defaults
const stages = __ENV.LOAD_TEST_STAGES
  ? JSON.parse(__ENV.LOAD_TEST_STAGES)
  : [
      { duration: '30s', target: 600 },
      { duration: '30s', target: 600 },
      { duration: '30s', target: 60 },
      { duration: '2m', target: 60 },
      { duration: '30s', target: 0 },
    ];

// Configuration
export const options = {
  // Scenarios for different load patterns
  scenarios: {
    // Ramp up to target RPS
    ramp_up: {
      executor: 'ramping-arrival-rate',
      startRate: parseInt(__ENV.START_RATE || '1'),
      timeUnit: '1s',
      preAllocatedVUs: parseInt(__ENV.PRE_ALLOCATED_VUS || '50'),
      maxVUs: parseInt(__ENV.MAX_VUS || '200'),
      stages: stages,
    },
  },

  thresholds: {
    http_req_failed: [__ENV.ERROR_THRESHOLD || 'rate<0.05'],
  },
};

// Get base URL from environment variable
const BASE_URL = __ENV.BASE_URL || 'http://localhost:8080';

// Get batch size from environment variable (default to 1 for single requests)
const BATCH_SIZE = parseInt(__ENV.BATCH_SIZE || '1');

let snippetIndex = 0;

export default function () {
  const params = {
    headers: {
      'Content-Type': 'application/json',
    },
    timeout: '100s',
  };

  let response;

  if (BATCH_SIZE === 1) {
    // Single request endpoint
    const snippet = snippets[snippetIndex % snippets.length];
    snippetIndex++;

    const payload = JSON.stringify({
      snippet: snippet,
      timeoutMs: 5000,
      stdin: null,
      executionType: 'unsafe',
    });

    response = http.post(`${BASE_URL}/api/v1/execute`, payload, params);

    check(response, {
      'status is 200': (r) => r.status === 200,
      'has exit code': (r) => {
        try {
          const body = JSON.parse(r.body);
          return body.exitCode !== undefined;
        } catch (e) {
          return false;
        }
      },
    });
  } else {
    // Batch request endpoint
    const requests = [];
    for (let i = 0; i < BATCH_SIZE; i++) {
      const snippet = snippets[snippetIndex % snippets.length];
      snippetIndex++;
      requests.push({
        snippet: snippet,
        timeoutMs: 5000,
        stdin: null,
        executionType: 'unsafe',
      });
    }

    const payload = JSON.stringify({
      requests: requests,
      batchTimeoutMs: 30000,
    });

    response = http.post(`${BASE_URL}/api/v1/execute/batch`, payload, params);

    check(response, {
      'status is 200': (r) => r.status === 200,
      'has responses': (r) => {
        try {
          const body = JSON.parse(r.body);
          return body.responses && body.responses.length === BATCH_SIZE;
        } catch (e) {
          return false;
        }
      },
      'all have exit codes': (r) => {
        try {
          const body = JSON.parse(r.body);
          return body.responses.every(res => res.exitCode !== undefined);
        } catch (e) {
          return false;
        }
      },
    });
  }
}
