export default function CreateKeyForm({ 
  userId, 
  setUserId, 
  tierId, 
  setTierId, 
  onSubmit, 
  onCancel,
  createdKey,
  onCopyKey,
  onDone
}) {
  if (createdKey) {
    return (
      <div className="success-card">
        <div className="success-icon">✓</div>
        <h3 style={{ marginBottom: '12px', color: '#065f46', fontSize: '20px' }}>
          API Key Created Successfully!
        </h3>
        <p style={{ fontSize: '14px', color: '#047857', marginBottom: '16px' }}>
          Copy this key now - you won't see it again!
        </p>
        <div className="key-display">
          {createdKey}
        </div>
        <div style={{ display: 'flex', gap: '12px', marginTop: '20px' }}>
          <button onClick={onCopyKey} className="btn btn-primary" style={{ flex: 1 }}>
            📋 Copy Key
          </button>
          <button onClick={onDone} className="btn btn-secondary" style={{ flex: 1 }}>
            Done
          </button>
        </div>

        <style>{`
          .success-card {
            background: #d1fae5;
            padding: 32px;
            border-radius: 16px;
            margin-top: 20px;
            text-align: center;
            border: 2px solid #6ee7b7;
          }

          .success-icon {
            width: 64px;
            height: 64px;
            background: #10b981;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 32px;
            color: white;
            margin: 0 auto 20px;
            box-shadow: 0 8px 20px rgba(16, 185, 129, 0.3);
          }

          .key-display {
            background: white;
            padding: 16px;
            border-radius: 12px;
            font-family: 'Courier New', monospace;
            word-break: break-all;
            font-size: 14px;
            color: #1f2937;
            border: 2px solid #6ee7b7;
            box-shadow: inset 0 2px 4px rgba(0, 0, 0, 0.05);
          }
        `}</style>
      </div>
    );
  }

  return (
    <div className="create-form">
      <h3 style={{ marginBottom: '24px', fontSize: '20px', color: '#1f2937' }}>
        Create New API Key
      </h3>
      
      <div className="form-group">
        <label>User ID</label>
        <input
          type="text"
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
          placeholder="e.g., demo-user"
          className="form-input"
        />
        <span className="form-hint">A unique identifier for this API key</span>
      </div>
      
      <div className="form-group">
        <label>Tier</label>
        <select
          value={tierId}
          onChange={(e) => setTierId(e.target.value)}
          className="form-input"
        >
          <option value="free">🆓 Free - 10 req/sec, 1M/month</option>
          <option value="pro">⭐ Pro - 100 req/sec, 10M/month</option>
          <option value="enterprise">🚀 Enterprise - 1000 req/sec, 100M/month</option>
        </select>
      </div>
      
      <div style={{ display: 'flex', gap: '12px', marginTop: '24px' }}>
        <button onClick={onSubmit} className="btn btn-primary" style={{ flex: 1 }}>
          Create Key
        </button>
        <button onClick={onCancel} className="btn btn-secondary" style={{ flex: 1 }}>
          Cancel
        </button>
      </div>

      <style>{`
        .create-form {
          margin-top: 20px;
        }

        .form-group {
          margin-bottom: 20px;
        }

        .form-group label {
          display: block;
          margin-bottom: 8px;
          font-size: 14px;
          font-weight: 600;
          color: #374151;
        }

        .form-input {
          width: 100%;
          padding: 12px 16px;
          border: 2px solid #e5e7eb;
          border-radius: 10px;
          font-size: 15px;
          transition: all 0.2s;
          background: white;
          font-family: inherit;
        }

        .form-input:focus {
          outline: none;
          border-color: #667eea;
          box-shadow: 0 0 0 4px rgba(102, 126, 234, 0.1);
        }

        .form-hint {
          display: block;
          margin-top: 6px;
          font-size: 13px;
          color: #6b7280;
        }

        .btn {
          padding: 12px 24px;
          border: none;
          border-radius: 10px;
          font-size: 15px;
          font-weight: 600;
          cursor: pointer;
          transition: all 0.2s;
        }

        .btn-primary {
          background: white;
          color: #111827;
          border: 1px solid #d1d5db;
          box-shadow: 0 1px 2px rgba(0, 0, 0, 0.05);
        }

        .btn-primary:hover {
          background: #f9fafb;
          border-color: #9ca3af;
          transform: translateY(-1px);
          box-shadow: 0 4px 6px rgba(0, 0, 0, 0.05);
        }

        .btn-secondary {
          background: transparent;
          color: #6b7280;
          border: 1px solid transparent;
        }

        .btn-secondary:hover {
          background: #f3f4f6;
          color: #374151;
        }
      `}</style>
    </div>
  );
}
