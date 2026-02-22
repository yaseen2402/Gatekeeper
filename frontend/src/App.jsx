import { useState, useEffect, useCallback } from 'react'
import api from './api'
import CurrentUsage from './components/CurrentUsage'
import QuotaStatus from './components/QuotaStatus'
import EndpointBreakdown from './components/EndpointBreakdown'
import ApiTester from './components/ApiTester'
import Toast from './components/Toast'
import CreateKeyForm from './components/CreateKeyForm'

function App() {
  const [apiKey, setApiKey] = useState(localStorage.getItem('apiKey') || '')
  const [tempApiKey, setTempApiKey] = useState('')
  const [toast, setToast] = useState(null)
  const [isAuthenticated, setIsAuthenticated] = useState(false)
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [userId, setUserId] = useState('')
  const [tierId, setTierId] = useState('free')
  const [createdKey, setCreatedKey] = useState(null)
  const [activeTab, setActiveTab] = useState('analytics')
  const [refreshKey, setRefreshKey] = useState(0)

  const showToast = useCallback((message, type = 'error') => {
    if (!message) {
      setToast(null)
      return
    }
    setToast({ message, type })
  }, [])

  const closeToast = useCallback(() => {
    setToast(null)
  }, [])

  useEffect(() => {
    if (apiKey) {
      api.setApiKey(apiKey)
      setIsAuthenticated(true)
    }
  }, [apiKey])

  const handleSetApiKey = () => {
    if (tempApiKey.trim()) {
      setApiKey(tempApiKey.trim())
      localStorage.setItem('apiKey', tempApiKey.trim())
      setTempApiKey('')
      showToast('API key configured successfully', 'success')
    } else {
      showToast('Please enter an API key', 'warning')
    }
  }

  const handleClearApiKey = () => {
    setApiKey('')
    setTempApiKey('')
    localStorage.removeItem('apiKey')
    setIsAuthenticated(false)
    showToast('API key cleared', 'info')
  }

  const handleCreateKey = async () => {
    if (!userId.trim()) {
      showToast('User ID is required', 'warning')
      return
    }

    try {
      const result = await api.createApiKey(userId, tierId)
      setCreatedKey(result.key)
      setUserId('')
      showToast('API key created successfully!', 'success')
    } catch (err) {
      showToast(err.response?.data?.error?.message || 'Failed to create API key', 'error')
    }
  }

  const handleCopyKey = () => {
    navigator.clipboard.writeText(createdKey)
    showToast('API key copied to clipboard!', 'success')
  }

  return (
    <div className="container">
      <div className="header">
        <h1>API Rate Limiter Dashboard</h1>
        <p>Monitor your API usage and rate limits in real-time</p>
        
        <div className="api-key-input">
          <input
            type="text"
            placeholder="Enter your API key"
            value={tempApiKey}
            onChange={(e) => setTempApiKey(e.target.value)}
            onKeyPress={(e) => e.key === 'Enter' && handleSetApiKey()}
          />
          <button onClick={handleSetApiKey}>Set API Key</button>
          {isAuthenticated && (
            <button onClick={handleClearApiKey} style={{ background: '#fff1f2', color: '#e11d48', borderColor: '#fecdd3' }}>
              Clear
            </button>
          )}
        </div>
        
        {isAuthenticated && (
          <div style={{ 
            marginTop: '16px', 
            padding: '12px 20px', 
            background: '#10b981',
            borderRadius: '12px',
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            color: 'white',
            fontSize: '14px',
            fontWeight: 600,
            boxShadow: '0 4px 12px rgba(16, 185, 129, 0.3)'
          }}>
            API Key Active
          </div>
        )}
      </div>

      {!isAuthenticated ? (
        <div className="card">
          <h2>Getting Started</h2>
          
          {!showCreateForm ? (
            <div style={{ textAlign: 'center', padding: '20px 0' }}>
              <p style={{ fontSize: '16px', color: '#6b7280', marginBottom: '20px' }}>
                Enter your API key above to view your usage dashboard.
              </p>
              <div style={{ 
                padding: '24px', 
                background: '#f9fafb', border: '1px solid #e5e7eb', 
                borderRadius: '12px',
                marginBottom: '20px'
              }}>
                <p style={{ fontSize: '15px', color: '#374151', fontWeight: 600, marginBottom: '12px' }}>
                  Don't have an API key?
                </p>
                <button 
                  onClick={() => setShowCreateForm(true)}
                  style={{ 
                    padding: '14px 32px', 
                    background: 'white', 
                    color: '#111827', 
                    border: '1px solid #d1d5db', 
                    borderRadius: '12px', 
                    cursor: 'pointer',
                    fontSize: '15px',
                    fontWeight: 600,
                    transition: 'all 0.2s',
                    boxShadow: '0 1px 3px rgba(0, 0, 0, 0.1)'
                  }}
                  onMouseOver={(e) => { e.target.style.transform = 'translateY(-1px)'; e.target.style.background = '#f9fafb'; e.target.style.borderColor = '#9ca3af'; }}
                  onMouseOut={(e) => { e.target.style.transform = 'translateY(0)'; e.target.style.background = 'white'; e.target.style.borderColor = '#d1d5db'; }}
                >
                  Create New API Key
                </button>
              </div>
            </div>
          ) : (
            <CreateKeyForm
              userId={userId}
              setUserId={setUserId}
              tierId={tierId}
              setTierId={setTierId}
              onSubmit={handleCreateKey}
              onCancel={() => setShowCreateForm(false)}
              createdKey={createdKey}
              onCopyKey={handleCopyKey}
              onDone={() => { setCreatedKey(null); setShowCreateForm(false); }}
            />
          )}
        </div>
      ) : (
        <>
          <div className="tabs">
            <button 
              className={activeTab === 'analytics' ? 'tab active' : 'tab'}
              onClick={() => setActiveTab('analytics')}
            >
              Analytics
            </button>
            <button 
              className={activeTab === 'tester' ? 'tab active' : 'tab'}
              onClick={() => setActiveTab('tester')}
            >
              API Tester
            </button>
            {activeTab === 'analytics' && (
              <button 
                className="tab"
                style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: '6px' }}
                onClick={() => setRefreshKey(prev => prev + 1)}
                title="Reload Data"
              >
                <svg width="16" height="16" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
                </svg>
                Reload
              </button>
            )}
          </div>

          {activeTab === 'analytics' ? (
            <div className="dashboard">
              <CurrentUsage key={`usage-${refreshKey}`} apiKey={apiKey} onError={showToast} />
              <QuotaStatus key={`quota-${refreshKey}`} apiKey={apiKey} onError={showToast} />
              <EndpointBreakdown key={`breakdown-${refreshKey}`} apiKey={apiKey} onError={showToast} />
            </div>
          ) : (
            <ApiTester apiKey={apiKey} onError={showToast} />
          )}
        </>
      )}

      {toast && (
        <Toast 
          message={toast.message} 
          type={toast.type} 
          onClose={closeToast}
        />
      )}
    </div>
  )
}

export default App
