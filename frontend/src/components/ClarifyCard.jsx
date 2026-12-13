import { useEffect, useRef, useState } from 'react'

export default function ClarifyCard({ questions, previous = [], onResume }) {
  const [answers, setAnswers] = useState(() => questions.map(() => ''))

  const card = useRef(null)

  // The left column scrolls on short screens, so bring the whole card into view.
  useEffect(() => {
    card.current.scrollIntoView({ block: 'nearest' })
  }, [])

  // Goes into the first empty box, where it can still be edited.
  function fill(text) {
    const empty = answers.findIndex((a) => !a)
    setAnswers(answers.map((a, i) => (i === Math.max(empty, 0) ? text : a)))
  }

  function submit(event) {
    event.preventDefault()
    onResume(answers.map((answer) => answer.trim()))
  }

  return (
    <form ref={card} className="block clarify" onSubmit={submit}>
      <h2>Your input is needed</h2>
      <p className="muted">The run is paused and will continue from this point.</p>
      {questions.map((question, index) => (
        <label key={question}>
          {question}
          <input
            autoFocus={index === 0}
            required
            maxLength={200}
            value={answers[index]}
            onChange={(event) => setAnswers(answers.map((a, i) => (i === index ? event.target.value : a)))}
          />
        </label>
      ))}
      {previous.length > 0 && (
        <div className="remembered">
          <span>For this role you answered before:</span>
          {previous.map((text) => (
            <button type="button" className="link" key={text} onClick={() => fill(text)}>{text}</button>
          ))}
        </div>
      )}
      <button className="primary">Resume run</button>
    </form>
  )
}
