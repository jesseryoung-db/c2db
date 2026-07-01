import { Suspense } from "react";
import { QueryErrorResetBoundary } from "@tanstack/react-query";
import { ErrorBoundary } from "react-error-boundary";
import { Settings2 } from "lucide-react";

import { useRulesSuspense, type RulesOut } from "@/lib/api";
import selector from "@/lib/selector";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";

interface RuleSettingsProps {
  excluded: string[];
  onChange: (next: string[]) => void;
}

function RuleList({ excluded, onChange }: RuleSettingsProps) {
  const { data: rules } = useRulesSuspense(selector<RulesOut>());

  const toggle = (name: string, enabled: boolean) => {
    onChange(enabled ? excluded.filter((r) => r !== name) : [...excluded, name]);
  };

  return (
    <ScrollArea className="max-h-[50vh] pr-3">
      <ul className="space-y-3">
        {rules.rules.map((rule) => {
          const enabled = !excluded.includes(rule.name);
          return (
            <li key={rule.name} className="flex items-start justify-between gap-4 rounded-md border p-3">
              <div className="space-y-0.5">
                <Label htmlFor={`rule-${rule.name}`} className="text-sm font-medium">
                  {rule.name}
                </Label>
                <p className="text-xs text-muted-foreground">{rule.description}</p>
              </div>
              <Switch
                id={`rule-${rule.name}`}
                checked={enabled}
                onCheckedChange={(v) => toggle(rule.name, v)}
              />
            </li>
          );
        })}
      </ul>
    </ScrollArea>
  );
}

export function RuleSettings({ excluded, onChange }: RuleSettingsProps) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="ghost" size="icon" aria-label="Conversion settings">
          <Settings2 />
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Conversion rules</DialogTitle>
          <DialogDescription>
            Turn individual rewrite rules on or off. Disabled rules are skipped on the next
            conversion. Saved in this browser.
          </DialogDescription>
        </DialogHeader>
        <QueryErrorResetBoundary>
          {({ reset }) => (
            <ErrorBoundary
              onReset={reset}
              fallbackRender={({ resetErrorBoundary }) => (
                <div className="space-y-3 py-4 text-center text-sm">
                  <p className="text-muted-foreground">Couldn't load the rule list.</p>
                  <Button variant="secondary" size="sm" onClick={resetErrorBoundary}>
                    Try again
                  </Button>
                </div>
              )}
            >
              <Suspense fallback={<Skeleton className="h-48 w-full" />}>
                <RuleList excluded={excluded} onChange={onChange} />
              </Suspense>
            </ErrorBoundary>
          )}
        </QueryErrorResetBoundary>
      </DialogContent>
    </Dialog>
  );
}

export default RuleSettings;
