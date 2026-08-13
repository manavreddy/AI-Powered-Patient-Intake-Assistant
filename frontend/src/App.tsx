import { useState, useRef, useEffect, useCallback } from 'react';
import './App.css';

type Role = 'user' | 'assistant' | 'system';

interface Message {
  role: Role;
  content: string;
}

interface Summary {
  chief_complaint: string;
  symptoms: string[];
  summary: string;
  risk_level: string;
  recommendation: string;
  requires_human: boolean;
  missing_information: string[];
}

function App() {
  const [sessionId] = useState(() => crypto.randomUUID());
  const [patientInfo, setPatientInfo] = useState<{name: string, age: string, gender: string, hint: string} | null>(null);
  const [messages, setMessages] = useState<Message[]>([
    { role: 'assistant', content: 'Hello! I am your AI Patient Intake Assistant. How can I help you today? Please describe any symptoms you are experiencing.' }
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [isEmergency, setIsEmergency] = useState(false);
  const [showRegistration, setShowRegistration] = useState(false);
  const sessionInitialized = useRef(false);
  
  const endOfMessagesRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // Guard against React Strict Mode double-fire
    if (sessionInitialized.current) return;
    sessionInitialized.current = true;

    fetch('http://localhost:8000/api/session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId })
    })
    .then(res => {
      if (!res.ok) throw new Error(`Session init failed: ${res.status}`);
      return res.json();
    })
    .then(data => {
      setPatientInfo({
        name: data.patient_name, 
        age: 'Confidential', 
        gender: 'Confidential', 
        hint: data.condition_hint
      });
    })
    .catch(err => console.error("Failed to init session:", err));
  }, [sessionId]);

  useEffect(() => {
    endOfMessagesRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const handleSend = useCallback(async (customMsg?: string) => {
    const msgToSend = typeof customMsg === 'string' ? customMsg : input;
    if (!msgToSend.trim() || loading) return;
    
    setMessages(prev => [...prev, { role: 'user', content: msgToSend }]);
    setInput('');
    setLoading(true);

    try {
      const response = await fetch('http://localhost:8000/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId, message: msgToSend })
      });

      if (!response.ok || !response.body) {
        throw new Error('Network response was not ok');
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      
      let assistantMsg = '';
      // Add placeholder for streamed response
      setMessages(prev => [...prev, { role: 'assistant', content: '' }]);

      let buffer = '';
      
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        
        buffer += decoder.decode(value, { stream: true });
        
        // Process complete SSE messages (double newline separated)
        const parts = buffer.split('\n\n');
        // Keep the last part as it may be incomplete
        buffer = parts.pop() || '';
        
        for (const part of parts) {
          if (!part.trim()) continue;
          
          const lines = part.split('\n');
          let currentEvent = '';
          let dataStr = '';
          
          for (const line of lines) {
            if (line.startsWith('event: ')) {
              currentEvent = line.substring(7).trim();
            } else if (line.startsWith('data: ')) {
              dataStr = line.substring(6).trim();
            }
          }
          
          if (!dataStr) continue;
          
          try {
            const data = JSON.parse(dataStr);
            
            if (currentEvent === 'token') {
              assistantMsg += data.content;
              setMessages(prev => {
                const newArr = [...prev];
                newArr[newArr.length - 1] = { ...newArr[newArr.length - 1], content: assistantMsg };
                return newArr;
              });
            } else if (currentEvent === 'done') {
              if (data.finished && data.summary) {
                setSummary(data.summary);
                setIsEmergency(data.emergency);
              }
              if (data.patient_profile) {
                let ageStr = 'N/A';
                if (data.patient_profile.dob) {
                  const birthDate = new Date(data.patient_profile.dob);
                  const today = new Date();
                  let age = today.getFullYear() - birthDate.getFullYear();
                  const m = today.getMonth() - birthDate.getMonth();
                  if (m < 0 || (m === 0 && today.getDate() < birthDate.getDate())) {
                    age--;
                  }
                  ageStr = age.toString();
                }
                setPatientInfo(prev => ({
                  name: `${data.patient_profile.first_name} ${data.patient_profile.last_name}`,
                  age: ageStr,
                  gender: data.patient_profile.gender || 'N/A',
                  hint: prev?.hint || ''
                }));
              }
            } else if (currentEvent === 'show_registration_form') {
              setShowRegistration(true);
            } else if (currentEvent === 'error') {
              console.error('Server error:', data.detail);
            }
          } catch (parseErr) {
            console.warn('Failed to parse SSE data:', dataStr, parseErr);
          }
        }
      }

    } catch (error) {
      console.error('Error communicating with backend:', error);
      setMessages(prev => [...prev, { role: 'system', content: 'Sorry, I encountered an error. Please try again.' }]);
    } finally {
      // Always stop loading, no matter what happened
      setLoading(false);
    }
  }, [input, loading, sessionId]);

  return (
    <div className="app-container">
      <header className="header">
        <h1>DocAssist</h1>
        {patientInfo && (
          <div className="patient-hint">
            <strong>Patient:</strong> {patientInfo.name === 'Anonymous' ? 'N/A' : patientInfo.name} &nbsp;|&nbsp;
            <strong>Age:</strong> {patientInfo.name === 'Anonymous' ? 'N/A' : patientInfo.age} &nbsp;|&nbsp;
            <strong>Gender:</strong> {patientInfo.name === 'Anonymous' ? 'N/A' : patientInfo.gender}
            <span className="hint-tooltip" title={patientInfo.hint}> ℹ️</span>
          </div>
        )}
      </header>
      
      <main className="main-content">
        {!summary ? (
          <div className="chat-container">
            <div className="messages-area">
              {messages.map((msg, idx) => (
                <div key={idx} className={`message-wrapper ${msg.role}`}>
                  <div className={`message-bubble ${msg.role}`}>
                    {msg.content}
                  </div>
                </div>
              ))}
              {loading && (
                <div className="message-wrapper assistant">
                  <div className="message-bubble assistant typing">
                    <span className="dot"></span>
                    <span className="dot"></span>
                    <span className="dot"></span>
                  </div>
                </div>
              )}
              <div ref={endOfMessagesRef} />
            </div>
            
            {showRegistration ? (
              <div className="registration-form-container" style={{ padding: '15px', borderTop: '1px solid #ccc', background: '#f9f9f9' }}>
                <h3>New Patient Registration</h3>
                <form onSubmit={async (e) => {
                  e.preventDefault();
                  const fd = new FormData(e.currentTarget);
                  const data = Object.fromEntries(fd.entries());
                  
                  // Combine phone numbers
                  data.phone = `${data.phone_country_code} ${data.phone_number}`;
                  data.emergency_contact_phone = `${data.emergency_country_code} ${data.emergency_phone_number}`;
                  
                  // Cleanup temp fields
                  delete data.phone_country_code;
                  delete data.phone_number;
                  delete data.emergency_country_code;
                  delete data.emergency_phone_number;
                  
                  data.session_id = sessionId;
                  
                  try {
                    setLoading(true);
                    const res = await fetch('http://localhost:8000/api/register', {
                      method: 'POST',
                      headers: {'Content-Type': 'application/json'},
                      body: JSON.stringify(data)
                    });
                    if (res.ok) {
                      await res.json();
                      setShowRegistration(false);
                      setPatientInfo({
                        name: `${data.first_name} ${data.last_name}`,
                        age: 'Registered', // Will update cleanly on next done event
                        gender: data.gender.toString(),
                        hint: ''
                      });
                      setMessages(prev => [...prev, { role: 'system', content: 'Successfully registered! The assistant will now continue.' }]);
                      // Trigger AI to resume
                      handleSend("I have completed the registration form.");
                    }
                  } catch (err) {
                    console.error(err);
                  } finally {
                    setLoading(false);
                  }
                }}>
                  <div style={{ display: 'flex', gap: '10px', marginBottom: '10px' }}>
                    <input name="first_name" placeholder="First Name" required />
                    <input name="last_name" placeholder="Last Name" required />
                  </div>
                  <div style={{ display: 'flex', gap: '10px', marginBottom: '10px' }}>
                    <input name="dob" type="date" required />
                    <select name="gender" required>
                      <option value="">Select Gender</option>
                      <option value="Male">Male</option>
                      <option value="Female">Female</option>
                      <option value="Other">Other</option>
                    </select>
                  </div>
                  <div style={{ display: 'flex', gap: '10px', marginBottom: '10px' }}>
                    <div style={{ display: 'flex', flex: 1, gap: '5px' }}>
                      <select name="phone_country_code" required style={{ width: '80px' }}>
                        <option value="+1">+1 (US)</option>
                        <option value="+44">+44 (UK)</option>
                        <option value="+91">+91 (IN)</option>
                        <option value="+61">+61 (AU)</option>
                      </select>
                      <input name="phone_number" placeholder="Phone Number" required style={{ flex: 1 }} />
                    </div>
                    <input name="email" type="email" placeholder="Email Address" required style={{ flex: 1 }} />
                  </div>
                  
                  <h4>Address</h4>
                  <div style={{ display: 'flex', gap: '10px', marginBottom: '10px' }}>
                    <input name="address_line1" placeholder="Street Address" required style={{ flex: 2 }} />
                    <input name="address_line2" placeholder="Apt/Suite (Optional)" style={{ flex: 1 }} />
                  </div>
                  <div style={{ display: 'flex', gap: '10px', marginBottom: '10px' }}>
                    <input name="city" placeholder="City" required />
                    <input name="state" placeholder="State/Province" required />
                    <input name="pincode" placeholder="ZIP/Pincode" required />
                  </div>

                  <h4>Emergency Contact</h4>
                  <div style={{ display: 'flex', gap: '10px', marginBottom: '10px' }}>
                    <input name="emergency_contact_name" placeholder="Contact Name" required style={{ flex: 1 }} />
                    <input name="emergency_contact_relation" placeholder="Relation" required style={{ flex: 1 }} />
                    <div style={{ display: 'flex', flex: 1, gap: '5px' }}>
                      <select name="emergency_country_code" required style={{ width: '80px' }}>
                        <option value="+1">+1 (US)</option>
                        <option value="+44">+44 (UK)</option>
                        <option value="+91">+91 (IN)</option>
                        <option value="+61">+61 (AU)</option>
                      </select>
                      <input name="emergency_phone_number" placeholder="Phone Number" required style={{ flex: 1 }} />
                    </div>
                  </div>

                  <h4>Medical History</h4>
                  <div style={{ marginBottom: '10px' }}>
                    <textarea name="medications" placeholder="Current Medications, Allergies, & Chronic Conditions" rows={3} style={{width: '100%'}} required></textarea>
                  </div>
                  <button type="submit" disabled={loading}>Submit Registration</button>
                </form>
              </div>
            ) : (
              <div className="input-area">
                <input 
                  type="text" 
                  value={input}
                  onChange={e => setInput(e.target.value)}
                  onKeyDown={e => e.key === 'Enter' && handleSend()}
                  placeholder="Type your symptoms here..."
                  disabled={loading}
                />
                <button onClick={() => handleSend(input)} disabled={loading || !input.trim()}>
                  Send
                </button>
              </div>
            )}
          </div>
        ) : (
          <div className="summary-container">
            <h2>Clinical Intake Summary</h2>
            {isEmergency && (
              <div className="emergency-alert">
                <strong>⚠️ URGENT MEDICAL ATTENTION RECOMMENDED ⚠️</strong>
                <p>Based on your symptoms, we strongly recommend seeking immediate medical care.</p>
              </div>
            )}
            <div className="summary-card">
              <h3>Chief Complaint</h3>
              <p>{summary.chief_complaint}</p>
              
              <h3>Symptoms</h3>
              <ul>
                {summary.symptoms.map((sym, i) => <li key={i}>{sym}</li>)}
              </ul>
              
              <h3>Clinical Summary</h3>
              <p>{summary.summary}</p>
              
              <h3>Risk Level</h3>
              <p className={`risk-level ${summary.risk_level?.toLowerCase()}`}>{summary.risk_level}</p>
              
              <h3>Recommendation</h3>
              <p>{summary.recommendation}</p>
              
              {summary.missing_information && summary.missing_information.length > 0 && (
                <>
                  <h3>Missing Information</h3>
                  <ul>
                    {summary.missing_information.map((info, i) => <li key={i}>{info}</li>)}
                  </ul>
                </>
              )}
            </div>
            <button className="restart-btn" onClick={() => window.location.reload()}>Start New Interview</button>
          </div>
        )}
      </main>
    </div>
  );
}

export default App;
