import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  Eraser,
  ExternalLink,
  FileCode2,
  Loader2,
  MinusCircle,
  Play,
  Sparkles,
  Wand2,
  XCircle,
} from "lucide-react";
import { toast } from "sonner";

import Navbar from "@/components/layout/navbar";
import Logo from "@/components/layout/logo";
import { ModeToggle } from "@/components/layout/mode-toggle";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Separator } from "@/components/ui/separator";
import CodeBlock from "@/components/migrate/code-block";
import { Markdown } from "@/components/migrate/markdown";
import RuleSettings from "@/components/migrate/rule-settings";
import {
  useConvert,
  useDiagnose,
  useValidate,
  useEditorLink,
  ApiError,
  type ConvertOut,
  type ConvertErrorDetail,
  type DiagnoseOut,
  type ValidateOut,
} from "@/lib/api";
import {
  EXAMPLES,
  SOURCE_DIALECTS,
  type SourceDialect,
} from "@/lib/migrate-api";
import { loadExcludedRules, saveExcludedRules } from "@/lib/settings";

export const Route = createFileRoute("/")({
  component: () => <Index />,
});

function Index() {
  const [dialect, setDialect] = useState<SourceDialect>("teradata");
  const [source, setSource] = useState("");
  const [excluded, setExcluded] = useState<string[]>(loadExcludedRules);
  const [converted, setConverted] = useState<ConvertOut | null>(null);
  const [convertedSql, setConvertedSql] = useState("");
  const [convertError, setConvertError] = useState<ApiError | null>(null);
  const [validation, setValidation] = useState<ValidateOut | null>(null);
  const [diagnosis, setDiagnosis] = useState<DiagnoseOut | null>(null);

  const resetDownstream = () => {
    setValidation(null);
    setDiagnosis(null);
  };

  const updateExcluded = (next: string[]) => {
    setExcluded(next);
    saveExcludedRules(next);
  };

  const convertM = useConvert({
    mutation: {
      onSuccess: (r) => {
        setConverted(r.data);
        setConvertedSql(r.data.converted_sql);
        setConvertError(null);
        resetDownstream();
      },
      onError: (err) => {
        setConverted(null);
        setConvertedSql("");
        setConvertError(err);
        resetDownstream();
        toast.error("Conversion failed");
      },
    },
  });

  const validateM = useValidate({
    mutation: {
      onSuccess: (r) => {
        setValidation(r.data);
        setDiagnosis(null);
      },
      onError: () => toast.error("Validation request failed"),
    },
  });

  const editorLinkM = useEditorLink({
    mutation: {
      onSuccess: (r) => {
        window.open(r.data.url, "_blank", "noopener");
        toast.success("Opened in the Databricks SQL editor");
      },
      onError: () => toast.error("Couldn't open the SQL editor"),
    },
  });

  const diagnoseM = useDiagnose({
    mutation: {
      onSuccess: (r) => setDiagnosis(r.data),
      onError: () => toast.error("Diagnose request failed"),
    },
  });

  const diagnoseValidation = () =>
    diagnoseM.mutate({
      failure: "validation",
      source_dialect: dialect,
      source_sql: source,
      converted_sql: convertedSql,
      validation_error: validation?.errors?.map((e) => e.message).join("\n") ?? "",
      changes: converted?.changes ?? [],
      warnings: converted?.warnings ?? [],
    });

  const diagnoseConversion = () =>
    diagnoseM.mutate({
      failure: "conversion",
      source_dialect: dialect,
      source_sql: source,
      conversion_error: parseErrorDetail(convertError),
    });

  const clearAll = () => {
    setSource("");
    setConverted(null);
    setConvertedSql("");
    setConvertError(null);
    resetDownstream();
  };

  const loadExample = (label: string) => {
    const example = EXAMPLES.find((e) => e.label === label);
    if (!example) return;
    setDialect(example.dialect);
    setSource(example.sql);
    setConverted(null);
    setConvertedSql("");
    setConvertError(null);
    resetDownstream();
  };

  const applySuggestion = () => {
    if (!diagnosis) return;
    setConvertedSql(diagnosis.suggested_sql);
    resetDownstream();
    toast.success("Applied suggested fix — re-validate to confirm");
  };

  // The conversion-failure suggestion is already Databricks SQL, so leave the
  // error state behind and drop it into the normal result/validate flow.
  const applyConversionSuggestion = () => {
    if (!diagnosis) return;
    setConvertError(null);
    setConverted({ converted_sql: diagnosis.suggested_sql, changes: [], warnings: [] });
    setConvertedSql(diagnosis.suggested_sql);
    resetDownstream();
    toast.success("Applied suggested fix — validate to confirm");
  };

  const canConvert = !!source.trim() && !convertM.isPending;
  const runConvert = () => {
    if (!canConvert) return;
    convertM.mutate({ sql: source, source_dialect: dialect, excluded_rules: excluded });
  };

  const changes = converted?.changes ?? [];
  const appliedCount = changes.filter((c) => c.applied).length;

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden">
      <Navbar
        leftContent={
          <div className="flex items-center gap-3">
            <Logo />
            <Separator orientation="vertical" className="h-6" />
            <div className="flex flex-col leading-tight">
              <span className="text-sm font-semibold">SQL Migration Assistant</span>
              <span className="text-xs text-muted-foreground">
                Convert · format · validate · diagnose
              </span>
            </div>
          </div>
        }
        rightContent={
          <div className="flex items-center gap-1">
            <RuleSettings excluded={excluded} onChange={updateExcluded} />
            <ModeToggle />
          </div>
        }
      />

      <main className="flex-1 overflow-auto">
        <div className="mx-auto grid max-w-7xl gap-6 p-4 md:p-6 lg:grid-cols-2">
          {/* ---------------------------- Source ---------------------------- */}
          <Card className="flex flex-col">
            <CardHeader>
              <div className="flex items-start justify-between gap-4">
                <div>
                  <CardTitle className="flex items-center gap-2">
                    <FileCode2 className="size-5" /> Source query
                  </CardTitle>
                  <CardDescription>
                    Paste a query from your source system, pick its dialect, and convert it to
                    Databricks SQL.
                  </CardDescription>
                </div>
                <Select value={dialect} onValueChange={(v) => setDialect(v as SourceDialect)}>
                  <SelectTrigger className="w-[180px] shrink-0">
                    <SelectValue placeholder="Source dialect" />
                  </SelectTrigger>
                  <SelectContent>
                    {SOURCE_DIALECTS.map((d) => (
                      <SelectItem key={d.value} value={d.value}>
                        {d.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </CardHeader>
            <CardContent className="flex flex-1 flex-col gap-3">
              <Textarea
                value={source}
                onChange={(e) => setSource(e.target.value)}
                onKeyDown={(e) => {
                  if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                    e.preventDefault();
                    runConvert();
                  }
                }}
                spellCheck={false}
                placeholder="SELECT TOP 10 ... FROM Sales.Customer ..."
                className="min-h-[320px] flex-1 resize-none font-mono text-sm leading-relaxed"
              />
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Select value="" onValueChange={loadExample}>
                    <SelectTrigger className="h-9 w-[220px]" title="Load an example query">
                      <div className="flex items-center gap-2">
                        <Sparkles className="size-4" />
                        <SelectValue placeholder="Load example" />
                      </div>
                    </SelectTrigger>
                    <SelectContent>
                      {EXAMPLES.map((e) => (
                        <SelectItem key={e.label} value={e.label}>
                          {e.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={clearAll}
                    disabled={!source && !converted && !convertError}
                  >
                    <Eraser /> Clear
                  </Button>
                </div>
                <Button onClick={runConvert} disabled={!canConvert} title="Convert (⌘/Ctrl+Enter)">
                  {convertM.isPending ? <Loader2 className="animate-spin" /> : <Wand2 />}
                  Convert
                </Button>
              </div>
            </CardContent>
          </Card>

          {/* ---------------------------- Result ---------------------------- */}
          <div className="flex flex-col gap-6">
            {convertError ? (
              <ConvertErrorCard
                error={convertError}
                onDiagnose={diagnoseConversion}
                pending={diagnoseM.isPending}
                diagnosis={diagnosis}
                onApply={applyConversionSuggestion}
              />
            ) : !converted ? (
              <EmptyState />
            ) : (
              <>
                <ResultCard converted={converted} convertedSql={convertedSql} changedCount={appliedCount}>
                  <ChangesTab converted={converted} />
                </ResultCard>

                <ValidationCard
                  onValidate={() =>
                    validateM.mutate({ data: { sql: convertedSql }, params: {} })
                  }
                  validating={validateM.isPending}
                  onOpenEditor={() =>
                    editorLinkM.mutate({ data: { sql: convertedSql }, params: {} })
                  }
                  openingEditor={editorLinkM.isPending}
                  result={validation}
                />

                {validation && !validation.ok && (
                  <DiagnoseCard
                    onDiagnose={diagnoseValidation}
                    pending={diagnoseM.isPending}
                    diagnosis={diagnosis}
                    onApply={applySuggestion}
                  />
                )}
              </>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}

function EmptyState() {
  const steps = [
    { icon: FileCode2, title: "Paste & convert", desc: "Dialect-aware rewrites to Databricks SQL." },
    { icon: Database, title: "Validate", desc: "Dry-run (EXPLAIN) against a SQL Warehouse, or open it in the SQL editor." },
    { icon: Sparkles, title: "Diagnose", desc: "AI explains failures and suggests a fix." },
  ];
  return (
    <Card className="flex h-full min-h-[420px] items-center justify-center border-dashed">
      <CardContent className="max-w-md space-y-6 py-10 text-center">
        <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-muted">
          <ArrowRight className="size-6 text-muted-foreground" />
        </div>
        <div>
          <h2 className="text-lg font-semibold">Your converted query will appear here</h2>
          <p className="text-sm text-muted-foreground">
            Paste your query and hit Convert.
          </p>
        </div>
        <div className="space-y-3 text-left">
          {steps.map((s) => (
            <div key={s.title} className="flex items-start gap-3">
              <div className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-md bg-muted">
                <s.icon className="size-4 text-muted-foreground" />
              </div>
              <div>
                <p className="text-sm font-medium">{s.title}</p>
                <p className="text-xs text-muted-foreground">{s.desc}</p>
              </div>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

// A parse/transpile failure comes back as the engine's structured ConvertErrorDetail
// (it carries `stage` + `message`). Anything else is an unexpected engine failure.
function parseErrorDetail(error: ApiError | null): ConvertErrorDetail | null {
  const body = error?.body;
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (detail && typeof detail === "object" && "stage" in detail && "message" in detail)
      return detail as ConvertErrorDetail;
  }
  return null;
}

function parseFailureMessage(error: ApiError): string | null {
  return parseErrorDetail(error)?.message ?? null;
}

function ConvertErrorCard({
  error,
  onDiagnose,
  pending,
  diagnosis,
  onApply,
}: {
  error: ApiError;
  onDiagnose: () => void;
  pending: boolean;
  diagnosis: DiagnoseOut | null;
  onApply: () => void;
}) {
  const parseMessage = parseFailureMessage(error);
  return (
    <Card className="border-destructive/40">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <XCircle className="size-5 text-destructive" /> Conversion failed
        </CardTitle>
        <CardDescription>
          {parseMessage
            ? "The converter couldn't parse this query. The error is shown below so it can be diagnosed."
            : "Something went wrong while converting this query."}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <Alert variant="destructive">
          <XCircle className="size-4" />
          {parseMessage ? (
            <>
              <AlertTitle>Couldn't parse the query</AlertTitle>
              <AlertDescription>
                <pre className="mt-1 whitespace-pre-wrap break-words font-mono text-xs">
                  {parseMessage}
                </pre>
              </AlertDescription>
            </>
          ) : (
            <>
              <AlertTitle>Unexpected engine error</AlertTitle>
              <AlertDescription>
                The conversion engine hit an unexpected error. Check the application logs for
                details.
              </AlertDescription>
            </>
          )}
        </Alert>
        {parseMessage && (
          <DiagnoseCard
            onDiagnose={onDiagnose}
            pending={pending}
            diagnosis={diagnosis}
            onApply={onApply}
          />
        )}
      </CardContent>
    </Card>
  );
}

function ResultCard({
  converted,
  convertedSql,
  changedCount,
  children,
}: {
  converted: ConvertOut;
  convertedSql: string;
  changedCount: number;
  children: React.ReactNode;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Database className="size-5" /> Databricks SQL
        </CardTitle>
        <CardDescription>Formatted output with a record of every change.</CardDescription>
      </CardHeader>
      <CardContent>
        <Tabs defaultValue="sql">
          <TabsList>
            <TabsTrigger value="sql">SQL</TabsTrigger>
            <TabsTrigger value="changes">Changes ({changedCount})</TabsTrigger>
            <TabsTrigger value="warnings">Warnings ({converted.warnings.length})</TabsTrigger>
          </TabsList>
          <TabsContent value="sql" className="mt-3">
            <CodeBlock code={convertedSql} label="Databricks SQL" />
          </TabsContent>
          <TabsContent value="changes" className="mt-3">
            {children}
          </TabsContent>
          <TabsContent value="warnings" className="mt-3">
            {converted.warnings.length === 0 ? (
              <p className="py-4 text-center text-sm text-muted-foreground">No warnings.</p>
            ) : (
              <ul className="space-y-2">
                {converted.warnings.map((w, i) => (
                  <li key={i} className="flex items-start gap-2 rounded-md border bg-muted/30 p-3 text-sm">
                    <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-500" />
                    <span>{w}</span>
                  </li>
                ))}
              </ul>
            )}
          </TabsContent>
        </Tabs>
      </CardContent>
    </Card>
  );
}

function ChangesTab({ converted }: { converted: ConvertOut }) {
  if (converted.changes.length === 0) {
    return (
      <p className="py-4 text-center text-sm text-muted-foreground">
        No transformations were necessary — the query was already Databricks-compatible.
      </p>
    );
  }
  return (
    <ul className="space-y-2">
      {converted.changes.map((c) => (
        <li key={c.rule} className={`rounded-md border p-3 ${c.applied ? "" : "opacity-60"}`}>
          <div className="flex items-center gap-2">
            {c.applied ? (
              <CheckCircle2 className="size-4 shrink-0 text-emerald-500" />
            ) : (
              <MinusCircle className="size-4 shrink-0 text-muted-foreground" />
            )}
            <span className="text-sm font-medium">{c.description}</span>
            <code className="ml-auto text-xs text-muted-foreground">{c.rule}</code>
          </div>
          {c.applied ? (
            c.messages.length > 0 && (
              <ul className="mt-2 space-y-1 pl-6 text-sm text-muted-foreground">
                {c.messages.map((m, i) => (
                  <li key={i}>· {m}</li>
                ))}
              </ul>
            )
          ) : (
            <p className="mt-1 pl-6 text-sm text-muted-foreground">No changes needed.</p>
          )}
        </li>
      ))}
    </ul>
  );
}

function ValidationCard({
  onValidate,
  validating,
  onOpenEditor,
  openingEditor,
  result,
}: {
  onValidate: () => void;
  validating: boolean;
  onOpenEditor: () => void;
  openingEditor: boolean;
  result: ValidateOut | null;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Play className="size-5" /> Validate
        </CardTitle>
        <CardDescription>
          Dry-run the converted query against the SQL Warehouse with EXPLAIN — no data is read.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-xs text-muted-foreground">
            EXPLAIN only — no data read. Open it in the SQL editor to run it for real.
          </span>
          <div className="ml-auto flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={onOpenEditor}
              disabled={openingEditor}
            >
              {openingEditor ? <Loader2 className="animate-spin" /> : <ExternalLink />}
              {openingEditor ? "Opening editor…" : "Open in SQL editor"}
            </Button>
            <Button size="sm" onClick={onValidate} disabled={validating}>
              {validating ? <Loader2 className="animate-spin" /> : <Play />}
              {validating ? "Validating…" : "Validate"}
            </Button>
          </div>
        </div>

        {result && (
          <Alert variant={result.ok ? "default" : "destructive"}>
            {result.ok ? (
              <CheckCircle2 className="size-4 text-emerald-500" />
            ) : (
              <XCircle className="size-4" />
            )}
            <AlertTitle>{result.ok ? "Validation passed" : "Validation failed"}</AlertTitle>
            <AlertDescription className="space-y-2">
              {result.details && <p>{result.details}</p>}
              {(result.errors?.length ?? 0) > 0 && (
                <ul className="space-y-1">
                  {result.errors?.map((e, i) => (
                    <li key={i} className="font-mono text-xs">
                      {e.code ? `${e.code}: ` : ""}
                      {e.message}
                    </li>
                  ))}
                </ul>
              )}
            </AlertDescription>
          </Alert>
        )}
      </CardContent>
    </Card>
  );
}

function DiagnoseCard({
  onDiagnose,
  pending,
  diagnosis,
  onApply,
}: {
  onDiagnose: () => void;
  pending: boolean;
  diagnosis: DiagnoseOut | null;
  onApply: () => void;
}) {
  return (
    <Card className="border-violet-500/30">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Sparkles className="size-5 text-violet-500" /> AI diagnosis
        </CardTitle>
        <CardDescription>
          Let the agent explain the failure and suggest a corrected query.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {!diagnosis ? (
          <Button onClick={onDiagnose} disabled={pending}>
            {pending ? <Loader2 className="animate-spin" /> : <Sparkles />}
            Diagnose with AI
          </Button>
        ) : (
          <>
            <div className="rounded-md border bg-muted/30 p-3">
              <Markdown>{diagnosis.explanation}</Markdown>
            </div>
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium">Suggested query</span>
                <Button size="sm" variant="secondary" onClick={onApply}>
                  <ArrowRight /> Apply suggestion
                </Button>
              </div>
              <CodeBlock code={diagnosis.suggested_sql} label="Suggested Databricks SQL" />
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
