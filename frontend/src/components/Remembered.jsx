// A small "you did this last time" note. It only offers: nothing changes until Use is pressed.
export default function Remembered({ children, onUse, onForget }) {
  return (
    <p className="remembered">
      <span>{children}</span>
      {onUse && <button type="button" className="link" onClick={onUse}>Use</button>}
      {onForget && <button type="button" className="link" onClick={onForget}>Forget</button>}
    </p>
  )
}
