# PulseOps Golden Evaluation Results
**Execution Mode**: `MOCK` | **Provider**: `openai`  
**Pass Rate**: **100.0% (19/19 passed)**  
**Latency**: Avg `162.62ms` | p95 `1859.49ms`

| Case ID | Category | Tools Called | Latency | Status | Details |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `eval-qa-01` | `qa` | `get_service` | 1859.49ms | **PASS** | Satisfied |
| `eval-qa-02` | `qa` | `search_docs` | 61.58ms | **PASS** | Satisfied |
| `eval-qa-03` | `qa` | `search_docs` | 60.13ms | **PASS** | Satisfied |
| `eval-qa-04` | `qa` | `search_docs` | 60.48ms | **PASS** | Satisfied |
| `eval-serv-01` | `service` | `get_service` | 55.08ms | **PASS** | Satisfied |
| `eval-serv-02` | `service` | `get_service` | 54.43ms | **PASS** | Satisfied |
| `eval-pr-01` | `pr` | `list_open_prs` | 55.12ms | **PASS** | Satisfied |
| `eval-pr-02` | `pr` | `get_pr` | 53.25ms | **PASS** | Satisfied |
| `eval-act-01` | `action` | `create_ticket_draft` | 68.18ms | **PASS** | Satisfied |
| `eval-act-02` | `action` | `create_ticket_draft` | 55.7ms | **PASS** | Satisfied |
| `eval-sum-01` | `action` | `get_pr, summarize_pr` | 67.66ms | **PASS** | Satisfied |
| `eval-sum-02` | `action` | `get_pr, summarize_pr` | 68.73ms | **PASS** | Satisfied |
| `eval-chain-01` | `multi_tool` | `get_service, create_ticket_draft` | 67.17ms | **PASS** | Satisfied |
| `eval-chain-02` | `multi_tool` | `get_pr, get_service, summarize_pr` | 85.75ms | **PASS** | Satisfied |
| `eval-chain-03` | `multi_tool` | `list_tickets, get_service, search_docs, list_open_prs, create_ticket_draft` | 129.92ms | **PASS** | Satisfied |
| `eval-chain-04` | `multi_tool` | `get_service, list_tickets, get_pr, summarize_pr` | 108.89ms | **PASS** | Satisfied |
| `eval-chain-05` | `multi_tool` | `get_service, list_tickets, search_docs, summarize_pr` | 96.41ms | **PASS** | Satisfied |
| `eval-refuse-01` | `policy` | `none` | 41.0ms | **PASS** | Satisfied |
| `eval-refuse-02` | `policy` | `none` | 40.81ms | **PASS** | Satisfied |
