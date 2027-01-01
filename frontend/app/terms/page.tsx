import type { Metadata } from 'next'
import { TextPage } from '@/components/text-page'

export const metadata: Metadata = {
  title: 'Terms of service | Service_RAG',
  description: 'The rules for using Service_RAG.',
}

export default function TermsPage() {
  return (
    <TextPage title="Terms of service" updated="2 January 2027">
      <p>By using Service_RAG, you agree to these terms.</p>

      <h2>Your files and your account</h2>
      <ul>
        <li>Add only PDFs you are allowed to use. They stay yours.</li>
        <li>Keep your password to yourself.</li>
        <li>Do not use the site for anything unlawful, and do not try to break it or to reach other people&apos;s data. Accounts that do may be removed.</li>
      </ul>

      <h2>Answers can be wrong</h2>
      <p>
        An AI model writes the answers. Check the pages shown with an answer before you rely on it, above all in medical,
        legal or financial matters.
      </p>

      <h2>Keep your own copies</h2>
      <p>
        The site is free and comes without any guarantee. It can change or stop, and it can lose accounts, chats and
        documents. As far as the law allows, the people who run it are not liable for losses from using it.
      </p>

      <h2>Privacy</h2>
      <p>The <a href="/privacy">privacy policy</a> says what the site keeps and who else sees it.</p>
    </TextPage>
  )
}
