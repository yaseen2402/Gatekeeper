import { useState, useEffect } from 'react'
import api from '../api'

function CurrentUsage({ apiKey, onError }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!apiKey) return

    let isMounted = true

    const fetchData = async () => {
      try {
        setLoading(true)
        const result = await api.getCurrentUsage()
        if (isMounted) {
          setData(result)
          onError(null)
        }
      } catch (err) {
        if (isMounted) {
          const errorMsg = err.response?.data?.error?.message || 'Failed to fetch current usage'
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
  }, [apiKey, onError])

  if (loading) {
    return (
      <div className="card">
        <h2>Current Usage</h2>
        <div className="loading">Loading...</div>
      </div>
    )
  }

  if (!data) return null

  const windows = [
    { key: 'perSecond', label: 'Per Second' },
    { key: 'perMinute', label: 'Per Minute' },
    { key: 'perHour', label: 'Per Hour' },
    { key: 'perDay', label: 'Per Day' },
    { key: 'billingPeriod', label: 'Billing Period' }
  ]

  return (
    <div className="card">
      <h2>Current Usage</h2>
      {windows.map(({ key, label }) => {
        const usage = data.usage[key]
        const limit = data.limits[key]
        const percentage = limit > 0 ? (usage / limit) * 100 : 0

        return (
          <div key={key} className="metric">
            <div style={{ flex: 1 }}>
              <div className="metric-label">{label}</div>
              <div className="metric-value">
                {usage.toLocaleString()} <span style={{ color: '#9ca3af', fontSize: '14px', fontWeight: 500 }}>/ {limit?.toLocaleString() || 'N/A'}</span>
              </div>
            </div>
            <div style={{ width: '120px' }}>
              <div className="progress-bar">
                <div
                  className={`progress-fill ${
                    percentage >= 95 ? 'danger' : percentage >= 80 ? 'warning' : ''
                  }`}
                  style={{ width: `${Math.min(percentage, 100)}%` }}
                />
              </div>
              <div style={{ fontSize: '12px', textAlign: 'right', marginTop: '4px', color: '#6b7280', fontWeight: 600 }}>
                {percentage.toFixed(1)}%
              </div>
            </div>
          </div>
        )
      })}
    </div>
  )
}

export default CurrentUsage
