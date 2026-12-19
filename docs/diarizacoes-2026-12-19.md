# Diagnóstico das diarizações em 19/12/2026

O PostgreSQL registrava 68 tentativas em ERROR. Considerando apenas a tentativa mais recente por entidade, 28 vídeos estavam com erro. Após a intervenção, 19 continuam em ERROR e nove aguardam processamento. As tentativas anteriores foram preservadas.

| Falha registrada | Histórico | Vídeos afetados antes | Ação |
| --- | ---: | ---: | --- |
| Pacotes de áudio com erro no FFmpeg | 35 | 15 | Obter áudio íntegro |
| Vídeo sem faixa de áudio | 1 | 1 | Obter versão com áudio |
| Caminho indisponível | 23 | 9 | Criadas nove tentativas com o caminho atual |
| Idioma regional rejeitado | 7 | 1 | Normalização no worker e recuperação de áudio local |
| Processo interrompido | 2 | 2 | Redução de memória no worker e diagnóstico de saída |

## Correções verificadas no banco

Os nove caminhos antigos estavam ausentes no NAS. Os atuais existem, têm faixa de áudio segundo o FFprobe e tamanho compatível com o backup. A decodificação integral foi confirmada para iN5FWbVfd48. A varredura integral dos demais foi interrompida para evitar leitura duplicada pela rede. A fila normal recebeu as novas tentativas em português, mantendo o modelo e os parâmetros de falantes. Todas estavam em PENDING na consulta final.

| Vídeo | Nova tarefa |
| --- | --- |
| iN5FWbVfd48 | de7ee073-7d7b-4f38-b9e4-e8256ba78cca |
| ESAw4G4MKDw | 15015894-ae0e-465e-851c-cd8b1ad442af |
| Lhxar7exA1Q | 0ab2f5b4-06c2-4492-918e-0f50ebae8a17 |
| 6vEaIIplKNY | 106067ee-7551-41df-bf2e-40e945ebf74b |
| DTbnvdv17m4 | 71669e3a-7eb9-4e2e-b1a5-03d9b27c57c8 |
| aZvaRSZhiBQ | 67af93a4-e49c-43f0-81f2-2e89579c4d3f |
| I1JBjT_AAsY | 7cc161e9-f60e-4c79-8554-062aa1e8dcf0 |
| XDqlu4PhtAQ | 72057bd4-fcfa-4ee2-8111-b5710de904ea |
| Y8KiHlerrH0 | 683cab34-ad16-4b11-bf72-8ae93db3be19 |

Fora dos 28 erros, X0Av_2CnjSY tinha PENDING com uma quebra de linha, histórico concluído e 598 segmentos salvos. O estado voltou a COMPLETED em transação com registro em step_tracking. A transcrição foi preservada.

## Pendências por vídeo

- **AAC** — 7fHZcec-WR4, 9zHYxjrmh-g, AI2wGh3Piqg, cmBYv1hFQn0, eETE37tZjAc, EV73lmoLhbw, FgtcBSWeDPk, hnek7QdoErM, HZwWcy4UTDU, kLQuJKERAyI, LipCj1Js4AU, nk39SpNhT8Q, nofruNUtM4I, sDekQ6l8-bA, yNJoJ-dshNE. Os logs registram erros de decodificação. A causa da corrupção não foi determinada. eETE37tZjAc estava privado. O YouTube recusou as demais recuperações por HTTP 403 ou exigiu autenticação. Os dois primeiros vídeos não tinham backup verificado. Nos demais, a verificação do backup comprova integridade da cópia, sem garantir áudio decodificável.
- **Sem áudio** — 8rQqAalLJdU. O FFmpeg encontrou somente vídeo. A nova transferência também foi recusada.
- **Idioma e AAC** — -dEAK3adk0U. Além de pt-BR rejeitado, o arquivo atual falhou no FFmpeg. A faixa recuperada em `.cache/diarization-repair/-dEAK3adk0U.webm` decodificou integralmente. Amostra em português, duração de 1.382,621 s contra 1.382,655 s no original. O NAS negou escrita e o SSH não autenticou. Falta disponibilizar a faixa ao worker e criar tentativa com idioma pt.
- **Interrupções** — uUssWDwrPzw (3h43) e ymPMi2LZpXo (4h57). Ambos falharam repetidamente em DIARIZATION após transcrição e alinhamento. Não há confirmação de falta de memória. Conferir logs do host e consumo de memória antes de repetir os trabalhos longos.

## Código e validação

O worker local procura o caminho atual quando o antigo desaparece e aceita backup verificado se necessário. Normaliza códigos regionais, distingue ausência de áudio, libera metadados de palavras antes da inferência de falantes e registra o código de saída do subprocesso. A alteração do decodificador FFmpeg já existia no workspace e foi preservada.

Passaram 37 testes do worker com SQLite e simulações, 69 do backend, Ruff e mypy do backend. A consulta de caminhos também foi usada no PostgreSQL real. O código local ainda precisa ser implantado. A inferência completa das novas tentativas permanece pendente. Nenhum original foi substituído.
