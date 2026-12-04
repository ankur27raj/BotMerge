export function Brand() {
  return (
    <div className="brand">
      <span className="mark" aria-hidden="true">
        <i />
        <i />
      </span>
      BotMerge
    </div>
  );
}
export function Alert({ message }: { message: string }) {
  return message ? (
    <p className="alert" role="alert">
      {message}
    </p>
  ) : null;
}
export function Status({ children }: { children: string }) {
  return (
    <span
      className={
        "status " +
        (["published", "approved", "live"].includes(children.toLowerCase())
          ? "good"
          : "")
      }
    >
      {children.replaceAll("_", " ")}
    </span>
  );
}
