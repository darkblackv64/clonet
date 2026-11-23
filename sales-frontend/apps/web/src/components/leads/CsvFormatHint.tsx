// Tells people what the importer expects without making them reformat
// anything: the matching logic lives in webserver/services/lead_import.py
// (keep the accepted names below in sync with `_HEADER_SYNONYMS` there).
export function CsvFormatHint() {
  return (
    <details className="mb-4 text-sm text-[var(--text-secondary)]">
      <summary className="cursor-pointer select-none text-[var(--text-tertiary)] hover:text-[var(--text-secondary)]">
        What should my file look like?
      </summary>
      <div className="mt-2 space-y-2 rounded-lg border border-[var(--border-default)] p-3">
        <p>
          Upload your list as you already have it (CSV, comma or semicolon
          separated). <strong>The only thing we need is an email column.</strong>{" "}
          Everything else is optional.
        </p>
        <p>
          We recognize columns by name and ignore capitalization:{" "}
          <em>Email</em> (or E-mail, Work Email), <em>Name</em> (or Full Name; a
          Last Name column is added), <em>Company</em> (or Account,
          Organization), <em>Phone</em>, <em>Timezone</em>. Any other column,
          like Title or Notes, is kept and helps the draft sound relevant.
        </p>
        <p>
          Rows without a valid email are skipped and listed after the import
          with the reason, so nothing is lost silently.{" "}
          <a
            href="/sample-backlog.csv"
            download
            className="text-[var(--accent-primary)] hover:underline"
          >
            See an example file
          </a>{" "}
          (optional).
        </p>
      </div>
    </details>
  );
}
