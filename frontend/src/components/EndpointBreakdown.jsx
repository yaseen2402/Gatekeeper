import { useState, useEffect } from 'react'
import api from '../api'

function EndpointBreakdown({ apiKey, onError }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [days, setDays] = useState(7)

  useEffect(() => {
    if (!apiKey) return

    let isMounted = true

    const fetchData = async () => {
      try {
        setLoading(true)
        const result = await api.getEndpointBreakdown(days)
        if (isMounted) {
          setData(result)
          onError(null)
        }
      } catch (err) {
        if (isMounted) {
          const errorMsg = err.response?.data?.error?.message || 'Failed to fetch endpoint breakdown'
          onError(errorMsg)
        }
      } finally {
        if (isMounted) {
          setLoading(false)
        }
      }
    }

    fetchData()

    return () => {
      isMounted = false
    }
  }, [apiKey, days, onError])

  if (loading) {
    return (
      <div className="card">
        <h2>Endpoint Breakdown</h2>
        <div className="loading">Loading...</div>
      </div>
    )
  }

  if (!data || !data.endpoints || data.endpoints.length === 0) {
    return (
      <div className="card">
        <h2>Endpoint Breakdown</h2>
        <div style={{ padding: '20px', textAlign: 'center', color: '#666' }}>
          No endpoint data available
        </div>
      </div>
    )
  }

  return (
    <div className="card" style={{ gridColumn: '1 / -1' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px', flexWrap: 'wrap', gap: '16px' }}>
        <h2>Endpoint Breakdown</h2>
        <select
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
          style={{ 
            padding: '10px 16px', 
            borderRadius: '10px', 
            border: '2px solid #e5e7eb',
            fontSize: '14px',
            fontWeight: 600,
            color: '#374151',
            cursor: 'pointer',
            background: 'white',
            transition: 'all 0.2s'
          }}
        >
          <option value={1}>Last 24 hours</option>
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
        </select>
      </div>

      <ul className="endpoint-list">
        {data.endpoints.map((endpoint, index) => (
          <li key={index} className="endpoint-item">
            <div className="endpoint-name">{endpoint.endpoint}</div>
            <div className="endpoint-stats">
              <span>
                {endpoint.requests.toLocaleString()} requests
              </span>
              <span>
                {endpoint.successRate.toFixed(1)}% success
              </span>
              <span>
                {endpoint.avgResponseTime}ms avg
              </span>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}

export default EndpointBreakdown
