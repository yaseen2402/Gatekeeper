import { useState, useEffect } from 'react'
import api from '../api'

function QuotaStatus({ apiKey, onError }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!apiKey) return

    let isMounted = true

    const fetchData = async () => {
      try {
        setLoading(true)
        const result = await api.getQuotaStatus()
        if (isMounted) {
          setData(result)
          onError(null)
        }
      } catch (err) {
        if (isMounted) {
          const errorMsg = err.response?.data?.error?.message || 'Failed to fetch quota status'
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
        <h2>Quota Status</h2>
        <div className="loading">Loading...</div>
      </div>
    )
  }

  if (!data) return null

  const { quota, billingPeriod, estimatedExhaustion } = data
  const percentage = quota.percentage

  return (
    <div className="card">
      <h2>Quota Status</h2>
      
      <div style={{ marginBottom: '28px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '12px' }}>
          <span className="metric-label">Usage</span>
          <span className="metric-value" style={{ fontSize: '16px' }}>
            {quota.used.toLocaleString()} <span style={{ color: '#9ca3af', fontSize: '14px', fontWeight: 500 }}>/ {quota.limit.toLocaleString()}</span>
          </span>
        </div>
        
        <div className="progress-bar" style={{ height: '16px' }}>
          <div
            className={`progress-fill ${
              percentage >= 95 ? 'danger' : percentage >= 80 ? 'warning' : ''
            }`}
            style={{ width: `${Math.min(percentage, 100)}%` }}
          />
        </div>
        
        <div style={{ textAlign: 'center', marginTop: '16px', fontSize: '32px', fontWeight: 700, color: percentage >= 95 ? '#ef4444' : percentage >= 80 ? '#f59e0b' : '#667eea' }}>
          {percentage.toFixed(1)}%
        </div>
      </div>

      <div className="metric">
        <span className="metric-label">Remaining</span>
        <span className="metric-value">{quota.remaining.toLocaleString()}</span>
      </div>

      <div className="metric">
        <span className="metric-label">Billing Period</span>
        <span className="metric-value">{billingPeriod.daysRemaining} days left</span>
      </div>

      {estimatedExhaustion && (
        <div className="metric">
          <span className="metric-label">Estimated Exhaustion</span>
          <span className="metric-value" style={{ color: '#ef4444' }}>
            {estimatedExhaustion.daysUntil} days
          </span>
        </div>
      )}

      <div style={{ marginTop: '20px', padding: '16px', background: '#f9fafb', border: '1px solid #e5e7eb', borderRadius: '12px', fontSize: '13px', color: '#6b7280', fontWeight: 500 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span>{new Date(billingPeriod.start).toLocaleDateString()} - {new Date(billingPeriod.end).toLocaleDateString()}</span>
        </div>
      </div>
    </div>
  )
}

export default QuotaStatus
