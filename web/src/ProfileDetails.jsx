import { formatLabel, statusTone } from './ui.jsx'

export default function ProfileDetails({ profile, redact }) {
  const qualification = profile.qualification
  const compatibility = profile.compatibility
  const selection = profile.selection
  const selected = profile.selected_prompt
  const ranking = profile.ranking
  const prompts = profile.prompts || []
  const openerText = profile.opener
    ? profile.opener
    : redact
      ? 'Hidden (redacted)'
      : 'No opener generated'
  const vitals = profile.vitals || []

  return (
    <>
      {vitals.length > 0 && (
        <div className="chips">
          {vitals.map((vital, index) => (
            <span className="chip" key={`${vital.label}-${index}`}>
              <strong>{vital.label}:</strong> {vital.value}
            </span>
          ))}
        </div>
      )}

      <div className="profile-sections">
        <section className="profile-section">
          <h4 className="section-subtitle">Qualification</h4>
          {qualification ? (
            <>
              <p>{qualification.reason || 'No reason recorded.'}</p>
              {((qualification.cues || []).length > 0 ||
                (qualification.evidence || []).length > 0) && (
                <details className="m3-details">
                  <summary>
                    {(qualification.cues || []).length} cues ·{' '}
                    {(qualification.evidence || []).length} evidence
                  </summary>
                  {(qualification.cues || []).length > 0 && (
                    <p>
                      <strong>Cues:</strong>{' '}
                      {qualification.cues.join('; ')}
                    </p>
                  )}
                  {(qualification.evidence || []).length > 0 && (
                    <p>
                      <strong>Evidence:</strong>{' '}
                      {qualification.evidence.join('; ')}
                    </p>
                  )}
                </details>
              )}
            </>
          ) : (
            <p className="muted">Qualification not reached.</p>
          )}
        </section>

        {selection ? (
          <section className="profile-section">
            <h4 className="section-subtitle">Compatibility selection</h4>
            <p>
              <span className="kind-tag">
                selected {selection.selected_id || '—'}
              </span>{' '}
              <span className="muted">
                {selection.candidate_count ?? 0} candidates compared
              </span>
            </p>
            {(selection.order || []).length > 0 && (
              <p className="muted">
                Order: {(selection.order || []).join(' → ')}
              </p>
            )}
            {redact ? (
              <p className="muted">Evidence and reason hidden (redacted).</p>
            ) : (
              <>
                {selection.reason && <p>{selection.reason}</p>}
                {(selection.evidence || []).length > 0 && (
                  <details className="m3-details">
                    <summary>
                      {(selection.evidence || []).length} evidence
                    </summary>
                    <p>
                      <strong>Evidence:</strong>{' '}
                      {(selection.evidence || []).join('; ')}
                    </p>
                  </details>
                )}
              </>
            )}
          </section>
        ) : (
          <section className="profile-section">
            <h4 className="section-subtitle">Compatibility</h4>
            {compatibility ? (
              <>
                <p>
                  <span
                    className={`m3-status m3-status-${statusTone(compatibility.verdict)}`}
                  >
                    <span className="m3-status-dot" aria-hidden="true" />
                    {formatLabel(compatibility.verdict || 'unknown')}
                  </span>{' '}
                  <span className="muted">
                    source: {compatibility.source || 'unknown'}
                  </span>
                </p>
                {redact ? (
                  <p className="muted">
                    Evidence and reason hidden (redacted).
                  </p>
                ) : (
                  <>
                    {compatibility.reason && (
                      <p>{compatibility.reason}</p>
                    )}
                    {(compatibility.evidence || []).length > 0 && (
                      <details className="m3-details">
                        <summary>
                          {(compatibility.evidence || []).length} evidence
                        </summary>
                        <p>
                          <strong>Evidence:</strong>{' '}
                          {(compatibility.evidence || []).join('; ')}
                        </p>
                      </details>
                    )}
                  </>
                )}
              </>
            ) : (
              <p className="muted">Compatibility not reached.</p>
            )}
          </section>
        )}

        {prompts.length > 0 && (
          <section className="profile-section">
            <h4 className="section-subtitle">
              Profile prompts ({prompts.length})
            </h4>
            <ol className="ranking-list">
              {prompts.map((prompt, index) => {
                const options = prompt.options || []
                const answerText = prompt.answer || options.join(' · ')
                const missingAnswer =
                  !answerText && prompt.kind !== 'photo'
                return (
                  <li
                    key={`${prompt.kind}-${index}`}
                    className="ranking-item"
                  >
                    <div className="ranking-item-head">
                      <span className="kind-tag">
                        {formatLabel(prompt.kind)}
                      </span>
                      <span className="ranking-topic">{prompt.topic}</span>
                    </div>
                    {answerText && (
                      <p className="ranking-answer">{answerText}</p>
                    )}
                    {missingAnswer && (
                      <p className="ranking-answer ranking-missing">
                        Answer not recorded
                      </p>
                    )}
                  </li>
                )
              })}
            </ol>
          </section>
        )}

        <section className="profile-section">
          <h4 className="section-subtitle">Selected prompt</h4>
          {selected ? (
            <>
              <p>
                <span className="kind-tag">{formatLabel(selected.kind)}</span>{' '}
                {selected.topic}
              </p>
              {selected.answer && <p className="answer">{selected.answer}</p>}
              {(selected.options || []).length > 0 && (
                <ul className="options">
                  {selected.options.map((option) => (
                    <li key={option}>{option}</li>
                  ))}
                </ul>
              )}
              {selected.photo_description && (
                <p className="muted">{selected.photo_description}</p>
              )}
            </>
          ) : (
            <p className="muted">No prompt selected.</p>
          )}
          {ranking && (
            <details className="m3-details">
              <summary>
                Ranking ({(ranking.order || []).length} candidates)
              </summary>
              {ranking.reason && (
                <p className="muted ranking-reason">{ranking.reason}</p>
              )}
              <ol className="ranking-list">
                {(ranking.order || []).map((item, index) => {
                  const isSelected =
                    selected != null &&
                    selected.kind === item.kind &&
                    selected.topic === item.topic
                  const options = item.options || []
                  const answerText = item.answer || options.join(' · ')
                  const description = item.photo_description || ''
                  const missingAnswer =
                    !answerText &&
                    !description &&
                    item.kind !== 'photo'
                  return (
                    <li
                      key={`${item.id}-${index}`}
                      className={`ranking-item${isSelected ? ' is-selected' : ''}`}
                    >
                      <div className="ranking-item-head">
                        <span className="kind-tag">
                          {formatLabel(item.kind)}
                        </span>
                        <span className="ranking-topic">{item.topic}</span>
                        {isSelected && (
                          <span className="ranking-selected-tag">
                            selected
                          </span>
                        )}
                      </div>
                      {answerText && (
                        <p className="ranking-answer">{answerText}</p>
                      )}
                      {description && (
                        <p className="ranking-answer ranking-description">
                          {description}
                        </p>
                      )}
                      {missingAnswer && (
                        <p className="ranking-answer ranking-missing">
                          Answer not recorded in this older log
                        </p>
                      )}
                    </li>
                  )
                })}
              </ol>
            </details>
          )}
        </section>
      </div>

      <div className="opener-box">
        <p className="opener-label">Opener</p>
        <p className="opener-text">{openerText}</p>
      </div>
    </>
  )
}
