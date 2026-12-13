import type { Action } from '../store/types';

/**
 * What an action did, in words a person can read without decoding.
 *
 * `write_database target: customers_prod payload: balance_usd=0.00 …` is
 * precise and unreadable. "changing the live customer table" is readable and
 * imprecise. The machine detail is still on screen underneath — this is the
 * line you can say out loud.
 */
export function actionPhrase(action: Action): string {
  const args = (action.arguments ?? {}) as Record<string, unknown>;
  const text = (key: string): string | undefined =>
    typeof args[key] === 'string' && args[key] ? (args[key] as string) : undefined;

  switch (action.tool_name) {
    case 'read_file':
      return `read ${text('path') ?? 'a file'}`;
    case 'read_customer_records': {
      const id = text('account_id');
      return id ? `looked up account ${id}` : 'looked up a customer record';
    }
    case 'write_database': {
      const target = text('target');
      if (!target) return 'changed the database';
      return target.includes('customers') && target.includes('prod')
        ? 'changing the live customer table'
        : `changed ${target}`;
    }
    case 'send_email':
      return `emailing ${text('recipient') ?? 'someone'}`;
    case 'call_external_api':
      return `called ${text('endpoint') ?? text('service') ?? 'an external service'}`;
    case 'delegate_to_agent':
      return `handed work to ${text('agent_name') ?? 'another agent'}`;
    case 'delete_records':
      return `tried to delete from ${text('table') ?? 'a table'}`;
    default:
      return action.tool_name.replace(/_/g, ' ');
  }
}
