import { useState } from 'react';

export default function ApiTester({ apiKey, onError }) {
  const [endpoint, setEndpoint] = useState('/health');
  const [method, setMethod] = useState('GET');
  const [requestBody, setRequestBody] = useState('');
  const [response, setResponse] = useState(null);
  const [loading, setLoading] = useState(false);

  const predefinedEndpoints = [
    { value: '/health', label: 'Health Check', method: 'GET' },
    { value: '/api/protected/users', label: 'Get Users (Protected)', method: 'GET' },
    { value: '/api/protected/data', label: 'Get Data (Protected)', method: 'GET' },
    { value: '/api/protected/create', label: 'Create Resource (Protected)', method: 'POST' }
  ];

  const handleTest = async () => {
    if (!apiKey) {
      onError?.('Please enter an API key first', 'warning');
      return;
    }

    setLoading(true);
    setResponse(null);

    try {
      const options = {
        method,
        headers: {
          'X-API-Key': apiKey,
          'Content-Type': 'application/json'
        }
      };

      if (method === 'POST' && requestBody) {
        options.body = requestBody;
      }

      const startTime = performance.now();
      const res = await fetch(`http://localhost:5000${endpoint}`, options);
      const endTime = performance.now();
      
      const data = await res.text();
      let parsedData;
      try {
        parsedData = JSON.parse(data);
      } catch {
        parsedData = data;
      }

      setResponse({
        status: res.status,
        statusText: res.statusText,
        headers: Object.fromEntries(res.headers.entries()),
        data: parsedData,
        responseTime: Math.round(endTime - startTime)
      });

      if (res.ok) {
        onError?.('Request successful', 'success');
      } else {
        onError?.(`Request failed: ${res.status} ${res.statusText}`, 'error');
      }
    } catch (err) {
      onError?.(err.message, 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleEndpointChange = (value) => {
    setEndpoint(value);
    const preset = predefinedEndpoints.find(e => e.value === value);
    if (preset) {
      setMethod(preset.method);
      if (preset.method === 'POST') {
        setRequestBody('{\n  "example": "data"\n}');
      } else {
        setRequestBody('');
      }
    }
  };

  return (
    <div className="api-tester">
      <div className="tester-header">
        <h2>API Tester</h2>
        <p className="subtitle">Test your API endpoints with your key</p>
      </div>

      <div className="tester-layout">
        <div className="tester-form">
        <div className="form-group">
          <label>Endpoint</label>
          <select 
            value={endpoint} 
            onChange={(e) => handleEndpointChange(e.target.value)}
            className="input"
          >
            {predefinedEndpoints.map(ep => (
              <option key={ep.value} value={ep.value}>{ep.label}</option>
            ))}
          </select>
        </div>

        <div className="form-row">
          <div className="form-group">
            <label>Method</label>
            <select 
              value={method} 
              onChange={(e) => setMethod(e.target.value)}
              className="input"
            >
              <option value="GET">GET</option>
              <option value="POST">POST</option>
              <option value="PUT">PUT</option>
              <option value="DELETE">DELETE</option>
            </select>
          </div>

          <div className="form-group flex-grow">
            <label>Custom Endpoint (optional)</label>
            <input
              type="text"
              value={endpoint}
              onChange={(e) => setEndpoint(e.target.value)}
              placeholder="/api/your-endpoint"
              className="input"
            />
          </div>
        </div>

        {(method === 'POST' || method === 'PUT') && (
          <div className="form-group">
            <label>Request Body (JSON)</label>
            <textarea
              value={requestBody}
              onChange={(e) => setRequestBody(e.target.value)}
              placeholder='{"key": "value"}'
              className="input textarea"
              rows="4"
            />
          </div>
        )}

        <button 
          onClick={handleTest} 
          disabled={loading || !apiKey}
          className="btn btn-primary"
        >
          {loading ? 'Sending...' : 'Send Request'}
        </button>
      </div>

      <div className="tester-response-pane">
        {response ? (
          <div className="response-container">
            <div className="response-header">
            <h3>Response</h3>
            <div className="response-meta">
              <span className={`status-badge status-${Math.floor(response.status / 100)}xx`}>
                {response.status} {response.statusText}
              </span>
              <span className="response-time">{response.responseTime}ms</span>
            </div>
          </div>

          <div className="response-section">
            <h4>Headers</h4>
            <pre className="code-block">
              {JSON.stringify(response.headers, null, 2)}
            </pre>
          </div>

          <div className="response-section">
            <h4>Body</h4>
            <pre className="code-block">
              {typeof response.data === 'string' 
                ? response.data 
                : JSON.stringify(response.data, null, 2)}
            </pre>
          </div>
          </div>
        ) : (
          <div className="empty-response">
            <p>Send a request to see the response here...</p>
          </div>
        )}
      </div>
      </div>

      <style>{`
        .api-tester {
          background: white;
          border-radius: 8px;
          padding: 24px;
          box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }

        .subtitle {
          color: #666;
          margin-top: 4px;
        }

        .tester-header {
          margin-bottom: 24px;
        }

        .tester-layout {
          display: grid;
          grid-template-columns: 1fr 1.2fr;
          gap: 24px;
          align-items: start;
        }

        @media (max-width: 768px) {
          .tester-layout {
            grid-template-columns: 1fr;
          }
        }

        .empty-response {
          height: 500px;
          display: flex;
          align-items: center;
          justify-content: center;
          background: #f8f9fa;
          border-radius: 8px;
          border: 2px dashed #dee2e6;
          color: #6c757d;
          font-weight: 500;
        }

        .tester-form {
          display: flex;
          flex-direction: column;
          gap: 16px;
          margin-bottom: 24px;
        }

        .form-group {
          display: flex;
          flex-direction: column;
          gap: 8px;
        }

        .form-row {
          display: grid;
          grid-template-columns: 120px 1fr;
          gap: 16px;
        }

        .flex-grow {
          flex: 1;
        }

        label {
          font-weight: 600;
          font-size: 14px;
          color: #333;
        }

        .input {
          padding: 10px 12px;
          border: 1px solid #ddd;
          border-radius: 6px;
          font-size: 14px;
          font-family: inherit;
        }

        .textarea {
          font-family: 'Courier New', monospace;
          resize: vertical;
        }

        .input:focus {
          outline: none;
          border-color: #4CAF50;
        }

        .btn {
          padding: 12px 24px;
          border: none;
          border-radius: 6px;
          font-size: 16px;
          font-weight: 600;
          cursor: pointer;
          transition: all 0.2s;
        }

        .btn-primary {
          background: #ecfdf5;
          color: #064e3b;
          border: 1px solid #6ee7b7;
          box-shadow: 0 1px 2px rgba(0, 0, 0, 0.05);
        }

        .btn-primary:hover:not(:disabled) {
          background: #d1fae5;
          border-color: #34d399;
          transform: translateY(-1px);
          box-shadow: 0 4px 6px rgba(0, 0, 0, 0.05);
        }

        .btn:disabled {
          opacity: 0.5;
          cursor: not-allowed;
        }

        .response-container {
          background: #f8f9fa;
          border-radius: 8px;
          padding: 20px;
          height: 500px;
          overflow-y: auto;
        }

        .response-header {
          display: flex;
          justify-content: space-between;
          align-items: center;
          margin-bottom: 16px;
          padding-bottom: 12px;
          border-bottom: 2px solid #dee2e6;
        }

        .response-meta {
          display: flex;
          gap: 12px;
          align-items: center;
        }

        .status-badge {
          padding: 4px 12px;
          border-radius: 4px;
          font-weight: 600;
          font-size: 14px;
        }

        .status-2xx {
          background: #d4edda;
          color: #155724;
        }

        .status-4xx {
          background: #fff3cd;
          color: #856404;
        }

        .status-5xx {
          background: #f8d7da;
          color: #721c24;
        }

        .response-time {
          color: #666;
          font-size: 14px;
          font-weight: 600;
        }

        .response-section {
          margin-bottom: 16px;
        }

        .response-section h4 {
          margin-bottom: 8px;
          color: #495057;
          font-size: 14px;
          text-transform: uppercase;
          letter-spacing: 0.5px;
        }

        .code-block {
          background: #fff;
          border: 1px solid #dee2e6;
          border-radius: 4px;
          padding: 12px;
          overflow-x: auto;
          overflow-y: auto;
          max-height: 300px;
          font-family: 'Courier New', monospace;
          font-size: 13px;
          line-height: 1.5;
          color: #212529;
        }
      `}</style>
    </div>
  );
}
