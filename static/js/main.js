let selectedMode = null;
let audioRecorder = null;
let videoRecorder = null;
let audioChunks = [];
let videoChunks = [];
let recordingTimer = null;
let recordingSeconds = 0;
let currentQuestionNumber = 1;
let videoStream = null;

function initializeMode(mode) {
    selectedMode = mode;
    if (mode === 'video') {
        initVideoStream();
    }
}

function selectMode(mode) {
    selectedMode = mode;
}

async function initVideoStream() {
    try {
        videoStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
        document.getElementById('videoPreview').srcObject = videoStream;
    } catch (error) {
        console.error('Error accessing camera:', error);
        alert('Unable to access camera. Please check permissions.');
    }
}

function stopCamera() {
    if (videoStream) {
        videoStream.getTracks().forEach(track => track.stop());
        document.getElementById('videoPreview').srcObject = null;
        videoStream = null;
    }
}

async function startAudioRecording() {
    const btn = document.getElementById('audioRecordBtn');
    
    if (audioRecorder && audioRecorder.state === 'recording') {
        audioRecorder.stop();
        btn.textContent = 'Start Recording';
        btn.classList.remove('bg-gray-500');
        btn.classList.add('bg-gradient-to-r', 'from-red-500', 'to-pink-500');
        clearInterval(recordingTimer);
        document.getElementById('audioTimer').classList.add('hidden');
        return;
    }
    
    try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        audioRecorder = new MediaRecorder(stream);
        audioChunks = [];
        recordingSeconds = 0;
        
        audioRecorder.ondataavailable = (event) => {
            audioChunks.push(event.data);
        };
        
        audioRecorder.onstop = () => {
            const audioBlob = new Blob(audioChunks, { type: 'audio/wav' });
            const audioUrl = URL.createObjectURL(audioBlob);
            const audioPlayback = document.getElementById('audioPlayback');
            audioPlayback.src = audioUrl;
            audioPlayback.classList.remove('hidden');
            
            stream.getTracks().forEach(track => track.stop());
        };
        
        audioRecorder.start();
        btn.textContent = 'Stop Recording';
        btn.classList.remove('from-red-500', 'to-pink-500');
        btn.classList.add('bg-gray-500');
        
        document.getElementById('audioTimer').classList.remove('hidden');
        recordingTimer = setInterval(() => {
            recordingSeconds++;
            const minutes = Math.floor(recordingSeconds / 60);
            const seconds = recordingSeconds % 60;
            document.getElementById('audioTimer').textContent = 
                `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
        }, 1000);
    } catch (error) {
        console.error('Error accessing microphone:', error);
        alert('Unable to access microphone. Please check permissions.');
    }
}

async function startVideoRecording() {
    const btn = document.getElementById('videoRecordBtn');
    
    if (videoRecorder && videoRecorder.state === 'recording') {
        videoRecorder.stop();
        btn.textContent = 'Start Recording';
        btn.classList.remove('bg-gray-500');
        btn.classList.add('bg-gradient-to-r', 'from-red-500', 'to-pink-500');
        clearInterval(recordingTimer);
        document.getElementById('videoTimer').classList.add('hidden');
        return;
    }
    
    try {
        if (!videoStream) {
            await initVideoStream();
        }
        
        const videoPreview = document.getElementById('videoPreview');
        const stream = videoPreview.srcObject;
        
        videoRecorder = new MediaRecorder(stream);
        videoChunks = [];
        recordingSeconds = 0;
        
        videoRecorder.ondataavailable = (event) => {
            videoChunks.push(event.data);
        };
        
        videoRecorder.onstop = () => {
            const videoBlob = new Blob(videoChunks, { type: 'video/webm' });
        };
        
        videoRecorder.start();
        btn.textContent = 'Stop Recording';
        btn.classList.remove('from-red-500', 'to-pink-500');
        btn.classList.add('bg-gray-500');
        
        document.getElementById('videoTimer').classList.remove('hidden');
        recordingTimer = setInterval(() => {
            recordingSeconds++;
            const minutes = Math.floor(recordingSeconds / 60);
            const seconds = recordingSeconds % 60;
            document.getElementById('videoTimer').textContent = 
                `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
        }, 1000);
    } catch (error) {
        console.error('Error starting video recording:', error);
        alert('Unable to start recording. Please try again.');
    }
}

function submitAnswer() {
    if (!selectedMode) {
        alert('Please select an answer mode');
        return;
    }
    
    let answerData = {};
    
    if (selectedMode === 'text') {
        const answer = document.getElementById('textAnswerInput').value.trim();
        if (!answer) {
            alert('Please provide an answer');
            return;
        }
        answerData.answer_text = answer;
    } else if (selectedMode === 'audio') {
        if (audioChunks.length === 0) {
            alert('Please record your answer');
            return;
        }
        const audioBlob = new Blob(audioChunks, { type: 'audio/wav' });
        answerData.audio = audioBlob;
    } else if (selectedMode === 'video') {
        if (videoChunks.length === 0) {
            alert('Please record your answer');
            return;
        }
        const videoBlob = new Blob(videoChunks, { type: 'video/webm' });
        answerData.video = videoBlob;
    }
    
    document.getElementById('loadingModal').classList.remove('hidden');
    
    const formData = new FormData();
    formData.append('mode', selectedMode);
    formData.append('question_number', currentQuestionNumber);
    
    if (answerData.answer_text) {
        formData.append('answer_text', answerData.answer_text);
    }
    if (answerData.audio) {
        formData.append('audio', answerData.audio);
    }
    if (answerData.video) {
        formData.append('video', answerData.video);
    }
    
    fetch('/submit_answer', {
        method: 'POST',
        body: formData
    })
    .then(response => response.json())
    .then(data => {
        setTimeout(() => {
            document.getElementById('loadingModal').classList.add('hidden');
            
            if (data.completed) {
                window.location.href = '/generate_report';
            } else {
                currentQuestionNumber++;
                updateProgress();
                document.getElementById('questionNumber').textContent = currentQuestionNumber;
                document.getElementById('questionText').textContent = data.next_question;
                resetAnswerInputs();
            }
        }, 2000);
    })
    .catch(error => {
        document.getElementById('loadingModal').classList.add('hidden');
        console.error('Error:', error);
        alert('Error submitting answer. Please try again.');
    });
}

function skipQuestion() {
    if (confirm('Are you sure you want to skip this question?')) {
        document.getElementById('loadingModal').classList.remove('hidden');
        
        currentQuestionNumber++;
        updateProgress();
        
        fetch('/skip_question', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ question_number: currentQuestionNumber - 1 })
        })
        .then(response => response.json())
        .then(data => {
            setTimeout(() => {
                document.getElementById('loadingModal').classList.add('hidden');
                
                if (data.completed) {
                    window.location.href = '/generate_report';
                } else {
                    document.getElementById('questionNumber').textContent = currentQuestionNumber;
                    document.getElementById('questionText').textContent = data.next_question;
                    resetAnswerInputs();
                }
            }, 2000);
        })
        .catch(error => {
            document.getElementById('loadingModal').classList.add('hidden');
            console.error('Error:', error);
        });
    }
}

function updateProgress() {
    const progress = (currentQuestionNumber / 10) * 100;
    document.getElementById('progressBar').style.width = progress + '%';
}

function resetAnswerInputs() {
    document.getElementById('textAnswerInput').value = '';
    
    if (audioRecorder) {
        audioRecorder = null;
        audioChunks = [];
        document.getElementById('audioPlayback').classList.add('hidden');
    }
    if (videoRecorder) {
        videoRecorder = null;
        videoChunks = [];
    }
}