"use client";

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import Header from '../components/ui/Header';
import Navigation from '../components/ui/Navigation';
import Link from 'next/link';
import Image from 'next/image';
import { FaSpinner, FaCheck, FaTimes, FaArrowRight, FaPlus, FaThumbtack } from 'react-icons/fa';
import { useRouter } from 'next/navigation';
import { useAuthStore } from '../store/useAuthStore';
import ManageTopicsDrawer from '../components/topics/ManageTopicsDrawer';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

// Which option is right, and why, only comes back once the question is answered.
interface Option {
  id: number;
  text: string;
}

// The topics the learner is pursuing (state "active"), in their own order.
interface QuizTopic {
  topic_id: number;
  name: string;
  pinned: boolean;
  document_count: number;
  question_count: number;
}

interface QuizTopics {
  topics: QuizTopic[];
  ai_available: boolean;
  ai_consent: 'accepted' | 'declined' | null;
  // Questions are being written for some of the learner's material right now.
  preparing: boolean;
}

function emptyTopicHint(topic: QuizTopic, info: QuizTopics): string {
  if (topic.document_count === 0) return 'Upload material for this topic to get questions';
  if (info.preparing) return 'Questions are being prepared…';
  if (info.ai_available && info.ai_consent !== 'accepted') return 'Turn on AI simplification to get questions from your material';
  return 'No questions from your material yet';
}

interface Question {
  id: number;
  text: string;
  topic_id: number;
  topic_name: string;
  image_path: string | null;
  lecture_reference: string | null;
  options: Option[];
}

export default function QuizzesPage() {
  const router = useRouter();
  const token = useAuthStore((state) => state.token);
  const hydrated = useAuthStore((state) => state.hydrated);
  const logout = useAuthStore((state) => state.logout);
  const [quizTopics, setQuizTopics] = useState<QuizTopics | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [manageTopicsOpen, setManageTopicsOpen] = useState(false);
  const [selectedTopic, setSelectedTopic] = useState<number | null>(null);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [currentQuestionIndex, setCurrentQuestionIndex] = useState(0);
  const [selectedOption, setSelectedOption] = useState<number | null>(null);
  const [isAnswered, setIsAnswered] = useState(false);
  const [isCorrect, setIsCorrect] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [questionStartedAt, setQuestionStartedAt] = useState(Date.now());
  const [feedbackExplanation, setFeedbackExplanation] = useState<string | null>(null);
  
  interface Stat {
    id: number;
    question_id: number;
    correct_attempts: number;
    incorrect_attempts: number;
    last_attempt_date: string;
    question_text: string;
    topic_name: string | null;
    success_rate: number;
  }
  
  const [stats, setStats] = useState<Stat[] | null>(null);

  useEffect(() => {
    if (!hydrated) return;
    if (!token) {
      router.replace('/login');
      return;
    }

    fetch(`${API_URL}/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
    }).then((response) => {
      if (response.status === 401) {
        logout();
        router.replace('/login');
      }
    });
  }, [hydrated, token, logout, router]);

  useEffect(() => {
    if (questions.length > 0 && !stats) setQuestionStartedAt(Date.now());
  }, [currentQuestionIndex, questions.length, stats]);
  
  const loadQuizTopics = useCallback(async () => {
    if (!token) return;
    try {
      const response = await fetch(`${API_URL}/quiz/topics`, { headers: { Authorization: `Bearer ${token}` } });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setQuizTopics(await response.json());
      setLoadError(false);
    } catch (error) {
      console.error('Error fetching topics:', error);
      setLoadError(true);
    }
  }, [token]);

  useEffect(() => {
    loadQuizTopics();
  }, [loadQuizTopics]);

  // New questions appear as soon as they're written.
  useEffect(() => {
    if (!quizTopics?.preparing) return;
    const timer = setInterval(loadQuizTopics, 5000);
    return () => clearInterval(timer);
  }, [quizTopics?.preparing, loadQuizTopics]);

  // null = all the topics the learner is pursuing.
  const startQuiz = useCallback(async (topicId: number | null) => {
    setSelectedTopic(topicId);
    setStats(null);
    setIsLoading(true);
    try {
      const response = await fetch(`${API_URL}/quiz/random?count=10${topicId === null ? '' : `&topic_id=${topicId}`}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setQuestions(await response.json());
      setCurrentQuestionIndex(0);
      setSelectedOption(null);
      setIsAnswered(false);
      setFeedbackExplanation(null);
      setLoadError(false);
    } catch (error) {
      console.error('Error fetching quiz questions:', error);
      setLoadError(true);
    } finally {
      setIsLoading(false);
    }
  }, [token]);

  // Links that start a quiz straight away: ?topic=<id> ("Practice" on a dashboard topic
  // card) and ?start=daily ("Start Daily Quiz" on the Overview page).
  const openedFromLink = useRef(false);
  useEffect(() => {
    if (!quizTopics || openedFromLink.current) return;
    openedFromLink.current = true;
    const params = new URLSearchParams(window.location.search);
    const withQuestions = quizTopics.topics.filter((topic) => topic.question_count > 0);
    const linked = withQuestions.find((topic) => String(topic.topic_id) === params.get('topic'));
    if (linked) startQuiz(linked.topic_id);
    else if (params.get('start') === 'daily' && withQuestions.length > 0) startQuiz(null);
  }, [quizTopics, startQuiz]);

  const handleOptionSelect = async (optionId: number) => {
    if (isAnswered) return;
    
    setSelectedOption(optionId);
    const currentQuestion = questions[currentQuestionIndex];
    const result = await submitAttempt(currentQuestion.id, optionId);
    if (result) {
      setIsCorrect(result.is_correct);
      setFeedbackExplanation(result.explanation);
      setIsAnswered(true);
    }
  };
  
  const submitAttempt = async (questionId: number, selectedOptionId: number) => {
    try {
      const response = await fetch(`${API_URL}/attempts`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          question_id: questionId,
          selected_option_id: selectedOptionId,
          time_spent_ms: Date.now() - questionStartedAt,
        }),
      });
      if (response.status === 401) {
        router.replace('/login');
        return null;
      }
      if (!response.ok) return null;
      return await response.json();
    } catch (error) {
      console.error('Error submitting attempt:', error);
      return null;
    }
  };
  
  const nextQuestion = () => {
    if (currentQuestionIndex < questions.length - 1) {
      setCurrentQuestionIndex(prevIndex => prevIndex + 1);
      setSelectedOption(null);
      setIsAnswered(false);
    } else {
      // Quiz completed
      fetchStats();
    }
  };
  
  const fetchStats = async () => {
    try {
      const response = await fetch(`${API_URL}/stats`, { headers: { Authorization: `Bearer ${token}` } });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      setStats(data);
    } catch (error) {
      console.error('Error fetching stats:', error);
    }
  };
  
  const resetQuiz = () => {
    startQuiz(selectedTopic);
  };
  
  const currentQuestion = questions[currentQuestionIndex];
  
  // Determine if a quiz is in progress - when questions are loaded and stats aren't showing yet
  const quizInProgress = questions.length > 0 && !stats && !isLoading;
  const questionTotal = quizTopics?.topics.reduce((sum, topic) => sum + topic.question_count, 0) ?? 0;
  const noTopics = quizTopics !== null && quizTopics.topics.length === 0;
  
  return (
    <div className="flex flex-col min-h-screen bg-canvas pb-16">
      <Header />
      
      <main className="flex-1 flex flex-col items-center justify-center p-4 sm:p-8">
        <div className={`w-full max-w-3xl mx-auto ${quizInProgress ? 'max-w-2xl' : ''}`}>
          {!quizInProgress && (
            <div className="flex flex-col sm:flex-row items-center justify-between mb-8">
              <div className="text-center sm:text-left mb-4 sm:mb-0">
                <h1 className="text-3xl sm:text-4xl font-bold mb-2 text-white">
                  Interactive Quizzes
                </h1>
                <p className="text-gray-400 max-w-lg">
                  Questions from the topics you&apos;re currently pursuing.
                </p>
              </div>
              
              <Link 
                href="/quizzes/create"
                className="flex items-center px-4 py-2 bg-grape text-on-accent rounded-lg hover:brightness-110 transition-colors"
              >
                <FaPlus className="mr-2" />
                Create Quiz
              </Link>
            </div>
          )}
          
          <div className={`bg-gray-900 rounded-xl ${quizInProgress ? 'p-4' : 'p-6'} shadow-lg border border-gray-800`}>
            {/* Topic Selection - Only show when not in a quiz */}
            {!quizInProgress && quizTopics && !noTopics && (
              <div className="mb-6">
                <p className="text-gray-400 mb-2">Choose one of your topics:</p>
                <ul className="space-y-2">
                  {quizTopics.topics.map((topic) => {
                    const empty = topic.question_count === 0;
                    return (
                      <li key={topic.topic_id}>
                        <button
                          type="button"
                          disabled={empty || isLoading}
                          onClick={() => startQuiz(topic.topic_id)}
                          className={`w-full text-left px-4 py-3 rounded-lg flex items-center justify-between gap-4 transition-colors border ${
                            empty
                              ? 'bg-gray-800/40 border-dashed border-gray-700 cursor-not-allowed'
                              : selectedTopic === topic.topic_id
                                ? 'bg-gray-800 border-grape'
                                : 'bg-gray-800 border-transparent hover:bg-gray-700'
                          }`}
                        >
                          <span className="min-w-0">
                            <span className={`flex items-center gap-2 font-medium ${empty ? 'text-gray-400' : 'text-white'}`}>
                              {topic.pinned && <FaThumbtack className="w-3 h-3 shrink-0 text-sky-400" aria-label="Pinned" />}
                              <span className="[overflow-wrap:anywhere]">{topic.name}</span>
                            </span>
                            {empty && <span className="block text-sm text-gray-400 mt-0.5">{emptyTopicHint(topic, quizTopics)}</span>}
                          </span>
                          {!empty && (
                            <span className="text-sm text-gray-400 shrink-0">
                              {topic.question_count} question{topic.question_count === 1 ? '' : 's'}
                            </span>
                          )}
                        </button>
                      </li>
                    );
                  })}
                </ul>
                {!quizTopics.ai_available ? (
                  <p className="text-sm text-gray-400 mt-4">AI questions from your material are not available on this server.</p>
                ) : (
                  quizTopics.ai_consent !== 'accepted' && (
                    <p className="text-sm text-gray-400 mt-4">
                      Turning on AI simplification adds questions from the material you upload.{' '}
                      <Link href="/library#ai-simplification" className="text-sky-400 hover:underline">
                        Open the switch in My Materials
                      </Link>
                    </p>
                  )
                )}
              </div>
            )}
            {loadError && !quizInProgress && (
              <p role="alert" className="text-sm text-red-400 mb-4">
                Could not load your quizzes.{' '}
                <button type="button" onClick={loadQuizTopics} className="underline">
                  Try again
                </button>
              </p>
            )}

            {isLoading || (!quizTopics && !loadError) ? (
              <div className="flex justify-center items-center py-20">
                <FaSpinner className="text-primary text-3xl animate-spin" />
              </div>
            ) : stats ? (
              // Quiz Results
              <div className="text-center py-8">
                <h2 className="text-2xl font-bold mb-4">Quiz Completed!</h2>
                <p className="text-lg mb-6">
                  Check out your performance statistics below:
                </p>
                
                <div className="bg-gray-800 rounded-lg p-4 mb-6">
                  {stats.filter((s: Stat) => questions.some(q => q.id === s.question_id)).map((stat: Stat, index: number) => (
                    <div key={index} className="mb-4 last:mb-0 p-3 bg-gray-900 rounded">
                      <p className="font-medium">{stat.question_text}</p>
                      <div className="flex justify-between items-center mt-2">
                        <span className="text-sm text-gray-400">
                          {stat.correct_attempts} correct / {stat.incorrect_attempts} incorrect
                        </span>
                        <span className={`text-sm font-bold ${
                          stat.success_rate > 70 ? 'text-green-500' : 
                          stat.success_rate > 40 ? 'text-yellow-500' : 'text-red-500'
                        }`}>
                          {Math.round(stat.success_rate)}% success
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
                
                <button
                  onClick={resetQuiz}
                  className="px-6 py-3 bg-grape text-on-accent rounded-lg font-medium hover:brightness-110 transition-colors"
                >
                  Start New Quiz
                </button>
              </div>
            ) : questions.length > 0 ? (
              // Quiz Questions
              <div>
                {quizInProgress && (
                  <button 
                    onClick={() => {
                      setQuestions([]);
                      setCurrentQuestionIndex(0);
                      setSelectedOption(null);
                      setIsAnswered(false);
                      setFeedbackExplanation(null);
                      loadQuizTopics();
                    }}
                    className="mb-4 p-2 rounded-full bg-gray-800 hover:bg-gray-700 transition-colors flex items-center text-gray-400 hover:text-white"
                    aria-label="Back to quiz selection"
                  >
                    <FaArrowRight className="transform rotate-180 mr-2" />
                    <span>Exit Quiz</span>
                  </button>
                )}
                <div className="flex justify-between items-center mb-4">
                  <span className="text-sm text-gray-400">
                    Question {currentQuestionIndex + 1} of {questions.length}
                  </span>
                  <span className="text-sm font-medium text-primary">
                    {currentQuestion.topic_name || 'General'}
                  </span>
                </div>
                
                <AnimatePresence mode="wait">
                  <motion.div
                    key={currentQuestionIndex}
                    initial={{ opacity: 0, y: 20 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -20 }}
                    transition={{ duration: 0.3 }}
                  >
                    <div className="mb-6">
                      <h3 className="text-xl font-medium mb-2">{currentQuestion.text}</h3>
                      {currentQuestion.image_path && (
                        <div className="mb-4 relative w-full h-64 rounded-lg overflow-hidden">
                          <Image 
                            src={currentQuestion.image_path.startsWith('http') 
                              ? currentQuestion.image_path 
                              : `${API_URL}${currentQuestion.image_path.startsWith('/') ? '' : '/'}${currentQuestion.image_path}`
                            } 
                            alt="Question image" 
                            className="rounded-lg object-contain"
                            fill
                            sizes="(max-width: 768px) 100vw, (max-width: 1200px) 50vw, 33vw"
                            priority
                          />
                        </div>
                      )}
                    </div>
                    
                    <div className="space-y-3 mb-6">
                      {currentQuestion.options.map(option => (
                        <button
                          key={option.id}
                          onClick={() => handleOptionSelect(option.id)}
                          className={`w-full text-left p-4 rounded-lg flex items-center justify-between transition-colors ${
                            selectedOption === option.id
                              ? !isAnswered
                                ? 'bg-gray-700'
                                : isCorrect
                                  ? 'bg-green-600/20 border border-green-500'
                                  : 'bg-red-600/20 border border-red-500'
                              : 'bg-gray-800 hover:bg-gray-700'
                          }`}
                          disabled={isAnswered}
                        >
                          <span>{option.text}</span>
                          {isAnswered && selectedOption === option.id && (
                            isCorrect ? (
                              <FaCheck className="text-green-500" />
                            ) : (
                              <FaTimes className="text-red-500" />
                            )
                          )}
                        </button>
                      ))}
                    </div>
                    
                    {isAnswered && (
                      <div className="mb-6">
                        <div className={`p-4 rounded-lg ${
                          isCorrect ? 'bg-green-600/20 border border-green-500' : 'bg-red-600/20 border border-red-500'
                        }`}>
                          <p className="font-medium mb-2">
                            {isCorrect ? 'Correct!' : 'Incorrect!'}
                          </p>
                          {feedbackExplanation && (
                            <p className="text-sm text-gray-300">
                              {feedbackExplanation}
                            </p>
                          )}
                        </div>
                      </div>
                    )}
                    
                    {isAnswered && (
                      <div className="flex justify-end">
                        <button
                          onClick={nextQuestion}
                          className="flex items-center px-4 py-2 bg-grape text-on-accent rounded-lg hover:brightness-110 transition-colors"
                        >
                          {currentQuestionIndex < questions.length - 1 ? (
                            <>Next Question <FaArrowRight className="ml-2" /></>
                          ) : (
                            <>Finish Quiz <FaArrowRight className="ml-2" /></>
                          )}
                        </button>
                      </div>
                    )}
                  </motion.div>
                </AnimatePresence>
              </div>
            ) : (
              // Nothing started yet
              noTopics ? (
                <div className="text-center py-12">
                  <h2 className="text-xl font-semibold text-white mb-2">You&apos;re not pursuing any topics yet</h2>
                  <p className="text-gray-400 mb-6">
                    Choose the topics you&apos;re studying, or upload material and file it under one.
                  </p>
                  <div className="flex flex-wrap justify-center gap-3">
                    <button
                      type="button"
                      onClick={() => setManageTopicsOpen(true)}
                      className="px-6 py-3 bg-grape text-on-accent rounded-lg font-medium hover:brightness-110 transition-colors"
                    >
                      Choose topics
                    </button>
                    <Link
                      href="/#chunker-studio"
                      className="px-6 py-3 bg-gray-800 hover:bg-gray-700 text-white rounded-lg font-medium transition-colors"
                    >
                      Upload material
                    </Link>
                  </div>
                </div>
              ) : quizTopics && (
                <div className="text-center pt-4 pb-2">
                  <button
                    type="button"
                    disabled={questionTotal === 0}
                    onClick={() => startQuiz(null)}
                    className="px-6 py-3 bg-grape text-on-accent rounded-lg font-medium hover:brightness-110 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    Start Random Quiz
                  </button>
                  <p className="text-sm text-gray-400 mt-2">Mixes questions from all my topics</p>
                </div>
              )
            )}
          </div>
        </div>
      </main>
      
      <Navigation />

      {manageTopicsOpen && token && (
        <ManageTopicsDrawer token={token} onClose={() => setManageTopicsOpen(false)} onChanged={loadQuizTopics} />
      )}
    </div>
  );
}
